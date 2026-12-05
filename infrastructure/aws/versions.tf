terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project        = "PRISM-LAB"
      Profile        = "aws-demo"
      Classification = "SYNTHETIC-LABORATORY-DEMONSTRATION"
      ManagedBy      = "terraform"
    }
  }
}
