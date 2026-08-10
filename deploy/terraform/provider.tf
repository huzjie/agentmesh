# AgentMesh Terraform — AWS provider configuration
#
# The provider uses the standard AWS credential chain:
#   1. AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY environment variables
#   2. ~/.aws/credentials (shared config)
#   3. EC2 instance role / ECS task IAM role
#
# No static credentials are stored in this file. The region defaults to
# us-east-1 and can be overridden with the `region` variable or the
# AWS_REGION environment variable (which takes precedence via the AWS SDK).

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "AgentMesh"
      ManagedBy   = "terraform"
      Environment = var.environment
    }
  }
}

# Fetch the caller identity early so `terraform plan` fails fast when no
# credentials are configured.
data "aws_caller_identity" "current" {}

data "aws_region" "current" {}
