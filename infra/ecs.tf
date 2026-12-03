resource "aws_ecs_cluster" "main" {
  name = "sundew"
  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}

resource "aws_cloudwatch_log_group" "ecs" {
  name              = "/sundew"
  retention_in_days = 7
}

locals {
  # Spelled out rather than taken from repository_url so the sandbox definitions are known at plan time and can be checked.
  registry = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com"
  image    = { for k in keys(aws_ecr_repository.repo) : k => "${local.registry}/${k}:${var.image_tag}" }

  log = {
    logDriver = "awslogs"
    options = {
      awslogs-group         = aws_cloudwatch_log_group.ecs.name
      awslogs-region        = var.region
      awslogs-stream-prefix = "ecs"
    }
  }

  env_common = {
    AWS_DEFAULT_REGION = var.region
    SQS_QUEUE_URL      = aws_sqs_queue.runs.url
  }

  env_worker = merge(local.env_common, {
    QA_SANDBOX         = "ecs"
    QA_ECS_CLUSTER     = aws_ecs_cluster.main.name
    QA_SANDBOX_SUBNETS = aws_subnet.sandbox.id
    QA_SANDBOX_SG      = aws_security_group.sandbox.id
    QA_EGRESS_PROXY    = "http://${aws_service_discovery_service.proxy.name}.${aws_service_discovery_private_dns_namespace.main.name}:3128"
    S3_BUCKET          = aws_s3_bucket.artifacts.bucket
  })

  secret_arn = merge(
    { for k, p in aws_ssm_parameter.external : k => p.arn },
    { database_url = aws_ssm_parameter.database_url.arn },
  )

  services = {
    api = {
      cpu     = 256, memory = 512, role = "api", sg = aws_security_group.api.id
      command = ["uvicorn", "qa.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
      ports   = [8000]
      env     = local.env_common
      secrets = { QA_API_KEY = "qa_api_key", DATABASE_URL = "database_url" }
    }
    worker = {
      cpu     = 512, memory = 1024, role = "worker", sg = aws_security_group.worker.id
      command = ["python", "-m", "qa.worker.main"]
      ports   = []
      env     = local.env_worker
      secrets = { ANTHROPIC_API_KEY = "anthropic_api_key", DATABASE_URL = "database_url", PROXY_SECRET = "proxy_secret" }
    }
    proxy = {
      cpu     = 256, memory = 512, role = null, sg = aws_security_group.proxy.id
      command = ["python", "-m", "qa.proxy.main"]
      ports   = [3128]
      env     = {}
      secrets = { PROXY_SECRET = "proxy_secret" }
    }
  }

  browser = {
    name             = "browser"
    image            = local.image["qa-sandbox"]
    essential        = true
    portMappings     = [{ containerPort = 3000, protocol = "tcp" }]
    logConfiguration = merge(local.log, { options = merge(local.log.options, { awslogs-stream-prefix = "sandbox" }) })
  }
}

resource "aws_ecs_task_definition" "service" {
  for_each                 = local.services
  family                   = "sundew-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.ecs["service_execution"].arn
  task_role_arn            = each.value.role == null ? null : aws_iam_role.ecs[each.value.role].arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }
  container_definitions = jsonencode([{
    name             = each.key
    image            = local.image["sundew-qa"]
    essential        = true
    command          = each.value.command
    portMappings     = [for p in each.value.ports : { containerPort = p, protocol = "tcp" }]
    environment      = [for k, v in each.value.env : { name = k, value = v }]
    secrets          = [for k, v in each.value.secrets : { name = k, valueFrom = local.secret_arn[v] }]
    logConfiguration = local.log
  }])
}

# Sandboxes: execution role only, no task role, no secrets (spec 6.6).
resource "aws_ecs_task_definition" "sandbox" {
  family                   = "sundew-sandbox"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 2048
  execution_role_arn       = aws_iam_role.ecs["sandbox_execution"].arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }
  container_definitions = jsonencode([local.browser])
}

# The shop variant runs as a sidecar named "app"; the worker sets QA_BUG on it. Its task_url is http://localhost:8080.
resource "aws_ecs_task_definition" "sandbox_shop" {
  family                   = "sundew-sandbox-shop"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 3072
  execution_role_arn       = aws_iam_role.ecs["sandbox_execution"].arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }
  container_definitions = jsonencode([
    merge(local.browser, { dependsOn = [{ containerName = "app", condition = "HEALTHY" }] }),
    {
      name      = "app"
      image     = local.image["shop"]
      essential = true
      # eclipse-temurin:8-jre ships curl. Spring Boot 1.5 on 1 vCPU takes tens of seconds; the worker waits 120 s for RUNNING.
      healthCheck = {
        command     = ["CMD-SHELL", "curl -fsS -o /dev/null http://localhost:8080/home || exit 1"]
        interval    = 5
        timeout     = 3
        retries     = 3
        startPeriod = 120
      }
      logConfiguration = merge(local.log, { options = merge(local.log.options, { awslogs-stream-prefix = "shop" }) })
    },
  ])
}

# Scaled to 1 in Task 17 after the images are pushed (aws ecs update-service); Terraform leaves the count alone.
resource "aws_ecs_service" "service" {
  for_each        = local.services
  name            = each.key
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.service[each.key].arn
  launch_type     = "FARGATE"
  desired_count   = 0
  network_configuration {
    subnets          = [aws_subnet.public[0].id]
    security_groups  = [each.value.sg]
    assign_public_ip = true
  }
  dynamic "service_registries" {
    for_each = each.key == "proxy" ? [1] : []
    content {
      registry_arn = aws_service_discovery_service.proxy.arn
    }
  }
  lifecycle {
    ignore_changes = [desired_count]
  }
}
