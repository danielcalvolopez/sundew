output "cluster" {
  value = aws_ecs_cluster.main.name
}

output "registry" {
  value = local.registry
}

output "public_subnet" {
  value = aws_subnet.public[0].id
}

output "worker_sg" {
  value = aws_security_group.worker.id
}

output "sandbox_subnet" {
  value = aws_subnet.sandbox.id
}

output "sandbox_sg" {
  value = aws_security_group.sandbox.id
}

output "rds_address" {
  value = aws_db_instance.main.address
}

output "sqs_queue_url" {
  value = aws_sqs_queue.runs.url
}

output "s3_bucket" {
  value = aws_s3_bucket.artifacts.bucket
}
