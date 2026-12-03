# IPv4 only: the proxy's is_global check admits NAT64 (64:ff9b::/96) and 6to4 (2002::/16), so no IPv6 anywhere.
resource "aws_vpc" "main" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "sundew" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

# API, worker, proxy and RDS (a DB subnet group needs two AZs; a public RDS endpoint needs an IGW route).
resource "aws_subnet" "public" {
  count                = 2
  vpc_id               = aws_vpc.main.id
  cidr_block           = "10.0.${count.index}.0/24"
  availability_zone_id = var.az_ids[count.index]
  tags                 = { Name = "sundew-public-${count.index}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# Sandbox tasks and the interface endpoints. No route to the internet: only the local route and the S3 gateway.
resource "aws_subnet" "sandbox" {
  vpc_id               = aws_vpc.main.id
  cidr_block           = "10.0.10.0/24"
  availability_zone_id = var.az_ids[0]
  tags                 = { Name = "sundew-sandbox" }
}

resource "aws_route_table" "sandbox" {
  vpc_id = aws_vpc.main.id
}

resource "aws_route_table_association" "sandbox" {
  subnet_id      = aws_subnet.sandbox.id
  route_table_id = aws_route_table.sandbox.id
}

resource "aws_security_group" "api" {
  name   = "sundew-api"
  vpc_id = aws_vpc.main.id
}

resource "aws_security_group" "worker" {
  name   = "sundew-worker"
  vpc_id = aws_vpc.main.id
}

resource "aws_security_group" "proxy" {
  name   = "sundew-proxy"
  vpc_id = aws_vpc.main.id
}

resource "aws_security_group" "sandbox" {
  name   = "sundew-sandbox"
  vpc_id = aws_vpc.main.id
}

resource "aws_security_group" "endpoints" {
  name   = "sundew-endpoints"
  vpc_id = aws_vpc.main.id
}

resource "aws_security_group" "rds" {
  name   = "sundew-rds"
  vpc_id = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "api_from_operator" {
  security_group_id = aws_security_group.api.id
  cidr_ipv4         = var.operator_cidr
  ip_protocol       = "tcp"
  from_port         = 8000
  to_port           = 8000
}

# The API, worker and proxy reach SQS, S3, ECS, SSM, Anthropic and the run's targets over the internet.
resource "aws_vpc_security_group_egress_rule" "internet" {
  for_each = {
    api    = aws_security_group.api.id
    worker = aws_security_group.worker.id
    proxy  = aws_security_group.proxy.id
  }
  security_group_id = each.value
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

resource "aws_vpc_security_group_ingress_rule" "proxy_from_sandbox" {
  security_group_id            = aws_security_group.proxy.id
  referenced_security_group_id = aws_security_group.sandbox.id
  ip_protocol                  = "tcp"
  from_port                    = 3128
  to_port                      = 3128
}

resource "aws_vpc_security_group_ingress_rule" "sandbox_from_worker" {
  security_group_id            = aws_security_group.sandbox.id
  referenced_security_group_id = aws_security_group.worker.id
  ip_protocol                  = "tcp"
  from_port                    = 3000
  to_port                      = 3000
}

resource "aws_vpc_security_group_egress_rule" "sandbox_to_endpoints" {
  security_group_id            = aws_security_group.sandbox.id
  referenced_security_group_id = aws_security_group.endpoints.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

# ECR image layers are served from S3, reached through the gateway endpoint.
resource "aws_vpc_security_group_egress_rule" "sandbox_to_s3" {
  security_group_id = aws_security_group.sandbox.id
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "sandbox_to_proxy" {
  security_group_id            = aws_security_group.sandbox.id
  referenced_security_group_id = aws_security_group.proxy.id
  ip_protocol                  = "tcp"
  from_port                    = 3128
  to_port                      = 3128
}

# Private DNS sends every task in the VPC (not only sandboxes) through the endpoints for ECR and logs.
resource "aws_vpc_security_group_ingress_rule" "endpoints_from_vpc" {
  security_group_id = aws_security_group.endpoints.id
  cidr_ipv4         = aws_vpc.main.cidr_block
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_operator" {
  security_group_id = aws_security_group.rds.id
  cidr_ipv4         = var.operator_cidr
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_tasks" {
  for_each = {
    api    = aws_security_group.api.id
    worker = aws_security_group.worker.id
  }
  security_group_id            = aws_security_group.rds.id
  referenced_security_group_id = each.value
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

# The sandbox reaches the proxy by name: proxy.sundew.local.
resource "aws_service_discovery_private_dns_namespace" "main" {
  name = "sundew.local"
  vpc  = aws_vpc.main.id
}

resource "aws_service_discovery_service" "proxy" {
  name = "proxy"
  dns_config {
    namespace_id   = aws_service_discovery_private_dns_namespace.main.id
    routing_policy = "MULTIVALUE"
    dns_records {
      ttl  = 10
      type = "A"
    }
  }
  force_destroy = true
}
