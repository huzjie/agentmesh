# AgentMesh Terraform — Remote state (S3 + DynamoDB lock)
#
# Remote state keeps the terraform.tfstate file out of git and enables team
# collaboration. Uncomment the `backend "s3"` block and replace the bucket /
# table names with ones that already exist in your account:
#
#   aws s3api create-bucket --bucket agentmesh-terraform-state --region us-east-1
#   aws dynamodb create-table \
#       --table-name agentmesh-terraform-locks \
#       --attribute-definitions AttributeName=LockID,AttributeType=S \
#       --key-schema AttributeName=LockID,KeyType=HASH \
#       --billing-mode PAY_PER_REQUEST
#
# Until this block is enabled, Terraform stores state locally in
# terraform.tfstate and no locking is performed.

terraform {
  # backend "s3" {
  #   bucket         = "agentmesh-terraform-state"
  #   key            = "agentmesh/terraform.tfstate"
  #   region         = "us-east-1"
  #   dynamodb_table = "agentmesh-terraform-locks"
  #   encrypt        = true
  # }
}
