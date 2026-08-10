# AgentMesh Terraform — Core infrastructure
#
# Deploys the AgentMesh API (image = "agentmesh/agentmesh:latest") as an
# AWS ECS service running on Fargate, fronted by an Application Load Balancer.
#
# Topology
# --------
#   Internet -> ALB (port 80) -> ECS Fargate service (port 8000, N replicas)
#
# Everything needed to make `terraform apply` succeed on a fresh AWS account
# is created here: VPC glue is reused from the *default* VPC (which already
# has an internet gateway and route tables), so no NAT gateway is required.
#
# State / credentials
# -------------------
# The provider reads the standard AWS credential chain. Remote state is
# configured in backend.tf (S3 + DynamoDB lock). Until that block is
# uncommented, state is stored locally.

# ------------------------------------------------------------------ #
# Networking (default VPC)
# ------------------------------------------------------------------ #

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# ------------------------------------------------------------------ #
# Security groups
# ------------------------------------------------------------------ #

# ALB: accept HTTP(S) from anywhere, forward to the ECS tasks.
resource "aws_security_group" "alb" {
  name        = "${var.name}-alb"
  description = "AgentMesh ALB — inbound HTTP/HTTPS"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTP from the internet"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = var.ingress_cidr_blocks
  }

  ingress {
    description = "HTTPS from the internet"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = var.ingress_cidr_blocks
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ECS tasks: only accept traffic from the ALB on the API port.
resource "aws_security_group" "ecs" {
  name        = "${var.name}-ecs"
  description = "AgentMesh ECS tasks — ingress from the ALB only"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "API port from the ALB"
    from_port       = var.container_port
    to_port         = var.container_port
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ------------------------------------------------------------------ #
# ECS cluster + service
# ------------------------------------------------------------------ #

resource "aws_ecs_cluster" "main" {
  name = var.name

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

# Execution role: lets Fargate pull images and write CloudWatch logs.
resource "aws_iam_role" "execution" {
  name = "${var.name}-ecs-execution"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
        Action    = "sts:AssumeRole"
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Task role: what the container itself may do (minimal by default).
resource "aws_iam_role" "task" {
  name = "${var.name}-ecs-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
        Action    = "sts:AssumeRole"
      }
    ]
  })
}

# ------------------------------------------------------------------ #
# CloudWatch log group
# ------------------------------------------------------------------ #

resource "aws_cloudwatch_log_group" "main" {
  name              = "/ecs/${var.name}"
  retention_in_days = var.log_retention_days
}

# ------------------------------------------------------------------ #
# Task definition
# ------------------------------------------------------------------ #

resource "aws_ecs_task_definition" "api" {
  family                   = var.name
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  container_definitions    = jsonencode([{
    name  = "api"
    image = var.image
    essential = true

    portMappings = [{
      containerPort = var.container_port
      protocol      = "tcp"
      appProtocol   = "http"
    }]

    environment = [
      { name = "AGENTMESH_ENV", value = var.environment },
      { name = "AGENTMESH_HOST", value = "0.0.0.0" },
      { name = "AGENTMESH_PORT", value = tostring(var.container_port) },
      { name = "AGENTMESH_LOG_LEVEL", value = var.log_level },
      { name = "AGENTMESH_DATABASE__URL", value = var.database_url },
      { name = "AGENTMESH_REDIS__URL", value = var.redis_url },
      { name = "OPENAI_API_KEY", value = var.openai_api_key },
      { name = "ANTHROPIC_API_KEY", value = var.anthropic_api_key },
      { name = "DEEPSEEK_API_KEY", value = var.deepseek_api_key },
    ]

    secrets = [
      {
        name      = "AGENTMESH_API_KEY"
        valueFrom = aws_ssm_parameter.api_key.arn
      },
      {
        name      = "AGENTMESH_JWT_SECRET"
        valueFrom = aws_ssm_parameter.jwt_secret.arn
      },
    ]

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.main.name
        "awslogs-region"        = data.aws_region.current.name
        "awslogs-stream-prefix" = "api"
      }
    }
  }])

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
}

# Secrets are stored in SSM Parameter Store (SecureString) so plaintext keys
# never live in the task definition.
resource "aws_ssm_parameter" "api_key" {
  name  = "/${var.name}/AGENTMESH_API_KEY"
  type  = "SecureString"
  value = var.agentmesh_api_key
}

resource "aws_ssm_parameter" "jwt_secret" {
  name  = "/${var.name}/AGENTMESH_JWT_SECRET"
  type  = "SecureString"
  value = var.jwt_secret
}

# ------------------------------------------------------------------ #
# ECS service (Fargate)
# ------------------------------------------------------------------ #

resource "aws_ecs_service" "api" {
  name            = "${var.name}-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.replicas
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = data.aws_subnets.default.ids
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = var.container_port
  }

  health_check_grace_period_seconds = 60

  depends_on = [aws_lb_listener.http]

  lifecycle {
    ignore_changes = [desired_count] # allow autoscaling / manual scale-out
  }
}

# ------------------------------------------------------------------ #
# Application Load Balancer
# ------------------------------------------------------------------ #

resource "aws_lb" "main" {
  name               = "${var.name}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = data.aws_subnets.default.ids
}

resource "aws_lb_target_group" "api" {
  name        = "${var.name}-tg"
  port        = var.container_port
  protocol    = "HTTP"
  vpc_id      = data.aws_vpc.default.id
  target_type = "ip"

  health_check {
    path                = "/health"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    timeout             = 5
    interval            = 30
    matcher             = "200"
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}
