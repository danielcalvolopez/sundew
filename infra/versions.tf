terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.74.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "3.9.1"
    }
  }
}

# Credentials come from the environment: export AWS_PROFILE=sundew.
provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "sundew" }
  }
}

data "aws_caller_identity" "current" {}
