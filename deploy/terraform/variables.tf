# AgentMesh Terraform — Variables
#
# Sensible defaults for a small production-ish deployment. Override any of
# these with a terraform.tfvars file, `-var`, or TF_VAR_* environment
# variables.

variable "name" {
  description = "Base name used to prefix all created resources"
  type        = string
  default     = "agentmesh"
}

variable "region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment label (used for tags and AGENTMESH_ENV)"
  type        = string
  default     = "production"
}

variable "image" {
  description = "AgentMesh API Docker image (tag included)"
  type        = string
  default     = "agentmesh/agentmesh:latest"
}

variable "cpu" {
  description = "Fargate CPU units (vCPU * 1024). 256 = 0.25 vCPU"
  type        = number
  default     = 512
}

variable "memory" {
  description = "Fargate memory in MiB (must be a valid pair with `cpu`)"
  type        = number
  default     = 1024
}

variable "replicas" {
  description = "Number of API task replicas to run"
  type        = number
  default     = 2
}

variable "container_port" {
  description = "Port the AgentMesh API listens on inside the container"
  type        = number
  default     = 8000
}

variable "ingress_cidr_blocks" {
  description = "CIDR blocks allowed to reach the ALB (restrict in production)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "log_retention_days" {
  description = "CloudWatch log retention for the API container logs"
  type        = number
  default     = 30
}

variable "log_level" {
  description = "AGENTMESH_LOG_LEVEL for the API container"
  type        = string
  default     = "INFO"
}

# ------------------------------------------------------------------ #
# Environment / secret values
# ------------------------------------------------------------------ #

variable "agentmesh_api_key" {
  description = "API key clients must send as the X-API-Key header"
  type        = string
  sensitive   = true
  default     = "change-me-in-production"
}

variable "jwt_secret" {
  description = "Secret used to sign AgentMesh JWT tokens"
  type        = string
  sensitive   = true
  default     = "change-me-in-production"
}

variable "database_url" {
  description = "PostgreSQL DSN for the AgentMesh persistence layer"
  type        = string
  sensitive   = true
  default     = "postgresql+asyncpg://agentmesh:agentmesh@localhost:5432/agentmesh"
}

variable "redis_url" {
  description = "Redis DSN for the AgentMesh message bus"
  type        = string
  sensitive   = true
  default     = "redis://localhost:6379/0"
}

variable "openai_api_key" {
  description = "OpenAI provider key (leave empty to disable that provider)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "anthropic_api_key" {
  description = "Anthropic provider key (leave empty to disable that provider)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "deepseek_api_key" {
  description = "DeepSeek provider key (leave empty to disable that provider)"
  type        = string
  sensitive   = true
  default     = ""
}
