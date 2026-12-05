output "url" {
  description = "HTTPS endpoint (point a DNS name covered by the ACM certificate at this ALB)."
  value       = "https://${aws_lb.this.dns_name}"
}

output "instance_id" {
  description = "Use with: aws ssm start-session --target <id>"
  value       = aws_instance.app.id
}

output "backup_bucket" {
  value = aws_s3_bucket.backups.bucket
}
