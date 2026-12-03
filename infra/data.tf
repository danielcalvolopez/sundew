# ponytail: operator-IP-restricted public endpoints instead of a bastion or VPN; demo lifetime only.
resource "random_password" "db" {
  length  = 32
  special = false # it goes into DATABASE_URL unescaped
}

resource "aws_db_subnet_group" "main" {
  name       = "sundew"
  subnet_ids = aws_subnet.public[*].id
}

resource "aws_db_parameter_group" "main" {
  name   = "sundew-postgres17"
  family = "postgres17"
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
}

resource "aws_db_instance" "main" {
  identifier              = "sundew"
  engine                  = "postgres"
  engine_version          = "17"
  instance_class          = "db.t4g.micro"
  allocated_storage       = 20
  storage_type            = "gp3"
  multi_az                = false
  availability_zone       = aws_subnet.public[0].availability_zone
  db_name                 = "sundew"
  username                = "sundew"
  password                = random_password.db.result
  db_subnet_group_name    = aws_db_subnet_group.main.name
  parameter_group_name    = aws_db_parameter_group.main.name
  vpc_security_group_ids  = [aws_security_group.rds.id]
  publicly_accessible     = true
  backup_retention_period = 0
  skip_final_snapshot     = true
  apply_immediately       = true
}

resource "aws_sqs_queue" "runs_dlq" {
  name = "runs-dlq"
}

resource "aws_sqs_queue" "runs" {
  name                       = "runs"
  visibility_timeout_seconds = 120 # the worker's VISIBILITY_S; its heartbeat extends it every 30 s
  message_retention_seconds  = 86400
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.runs_dlq.arn
    maxReceiveCount     = 3
  })
}

resource "aws_s3_bucket" "artifacts" {
  bucket        = "sundew-artifacts-${data.aws_caller_identity.current.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    id     = "expire-runs"
    status = "Enabled"
    filter {
      prefix = "runs/"
    }
    expiration {
      days = 30
    }
  }
}

# Set for real in Task 17, from the environment. Terraform never overwrites them.
resource "aws_ssm_parameter" "external" {
  for_each = toset(["anthropic_api_key", "qa_api_key", "proxy_secret"])
  name     = "/sundew/${each.key}"
  type     = "SecureString"
  value    = "placeholder"
  lifecycle {
    ignore_changes = [value]
  }
}

resource "aws_ssm_parameter" "db_password" {
  name  = "/sundew/db_password"
  type  = "SecureString"
  value = random_password.db.result
}

# The app reads a full DATABASE_URL (qa.db, migrations/env.py), so Terraform assembles it.
resource "aws_ssm_parameter" "database_url" {
  name  = "/sundew/database_url"
  type  = "SecureString"
  value = "postgresql://${aws_db_instance.main.username}:${random_password.db.result}@${aws_db_instance.main.address}:5432/${aws_db_instance.main.db_name}?sslmode=require"
}
