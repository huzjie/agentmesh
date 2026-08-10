# AgentMesh Terraform — Version constraints
#
# Pins the required Terraform CLI version and the AWS provider so the
# configuration behaves predictably across machines and CI runners.
#
# Requires:
#   - Terraform >= 1.5
#   - The hashicorp/aws provider (v5.x, the current stable major line)

terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}
