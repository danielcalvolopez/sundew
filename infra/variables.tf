variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "operator_cidr" {
  description = "The operator's public IP as a /32. Only it reaches the API and RDS."
  type        = string
}

variable "budget_email" {
  type = string
}

variable "budget_usd" {
  type    = number
  default = 20
}

# No default: a plan without the pushed tag fails instead of re-pointing every task at an unpushed one. Set it in
# terraform.tfvars (see README).
variable "image_tag" {
  description = "Tag of the sundew-qa, qa-sandbox and shop images (the git sha they were built from)."
  type        = string
}

# Zone IDs name the same physical zone in every account (names don't), and need no ec2:Describe* read.
# Both support Fargate Linux and the ECR and logs endpoints.
variable "az_ids" {
  type    = list(string)
  default = ["eun1-az1", "eun1-az2"]
}
