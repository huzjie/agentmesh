# AgentMesh Terraform — Outputs

output "alb_dns_name" {
  description = "Public DNS name of the Application Load Balancer (base URL for the API + SDKs)"
  value       = aws_lb.main.dns_name
}

output "cluster_name" {
  description = "Name of the ECS cluster running the AgentMesh service"
  value       = aws_ecs_cluster.main.name
}

output "service_name" {
  description = "Name of the ECS service fronted by the ALB"
  value       = aws_ecs_service.api.name
}

output "task_definition" {
  description = "Family:revision of the deployed task definition"
  value       = aws_ecs_task_definition.api.family_revision
}

output "api_url" {
  description = "HTTP base URL for the AgentMesh API"
  value       = "http://${aws_lb.main.dns_name}"
}

output "region" {
  description = "Region the deployment lives in"
  value       = data.aws_region.current.name
}

output "account_id" {
  description = "AWS account the deployment was created in"
  value       = data.aws_caller_identity.current.account_id
}
