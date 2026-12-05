variable "region" {
  description = "AWS region for the demonstration stack."
  type        = string
  default     = "ap-south-1"
}

variable "name" {
  description = "Name prefix for all resources."
  type        = string
  default     = "prism-lab-demo"
}

variable "operator_cidrs" {
  description = "CIDR blocks allowed to reach the HTTPS UI. There is deliberately no default: you must name the networks."
  type        = list(string)
  validation {
    condition     = length(var.operator_cidrs) > 0 && !contains(var.operator_cidrs, "0.0.0.0/0")
    error_message = "Provide at least one operator CIDR; 0.0.0.0/0 is refused for this demonstration profile."
  }
}

variable "instance_type" {
  description = "EC2 instance type (4 vCPU / 16 GiB recommended; see AWS_DEPLOYMENT.md)."
  type        = string
  default     = "m7i.xlarge"
}

variable "root_volume_gb" {
  type    = number
  default = 100
}

variable "image_uri" {
  description = "Container image URI for prism-lab (e.g. an ECR repository URI with tag)."
  type        = string
}

variable "tls_certificate_arn" {
  description = "ACM certificate ARN for the ALB HTTPS listener."
  type        = string
}

variable "ssm_prefix" {
  description = "SSM Parameter Store path holding SecureString parameters db_password and keystore_key, created out-of-band (never in Terraform state)."
  type        = string
  default     = "/prism-lab-demo"
}
