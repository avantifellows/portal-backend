# Separate from the AWS root: pointing the hostname at the ALB is the cutover step.
#   terraform init -backend-config="key=portal-backend/dns-staging/terraform.tfstate"
terraform {
  required_version = ">= 1.5.0"

  backend "s3" {
    bucket  = "111766607077-dbservice-test-terraform-state"
    region  = "ap-south-1"
    encrypt = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }
}

provider "aws" {
  region = "ap-south-1"
}

provider "cloudflare" {
  api_token = var.cloudflare_api_token
}

variable "cloudflare_api_token" {
  type      = string
  sensitive = true
}

variable "cloudflare_zone_id" {
  type = string
}

variable "name" {
  type        = string
  description = "Record name, e.g. staging-portal-backend"
}

variable "alb_name" {
  type    = string
  default = "af-load-balancer"
}

variable "lambda_api_id" {
  type        = string
  default     = null
  description = "API Gateway of the Lambda. When set, the hostname also works there."
}

variable "on_lambda" {
  type        = bool
  default     = false
  description = "Point the name at the Lambda. Set to false to move to ECS, back to true to undo."
}

variable "proxied" {
  type    = bool
  default = false
}

data "aws_lb" "shared" {
  name = var.alb_name
}

data "aws_acm_certificate" "wildcard" {
  count    = var.lambda_api_id == null ? 0 : 1
  domain   = "*.avantifellows.org"
  statuses = ["ISSUED"]
}

resource "aws_apigatewayv2_domain_name" "lambda" {
  count       = var.lambda_api_id == null ? 0 : 1
  domain_name = "${var.name}.avantifellows.org"

  domain_name_configuration {
    certificate_arn = data.aws_acm_certificate.wildcard[0].arn
    endpoint_type   = "REGIONAL"
    security_policy = "TLS_1_2"
  }
}

resource "aws_apigatewayv2_api_mapping" "lambda" {
  count       = var.lambda_api_id == null ? 0 : 1
  api_id      = var.lambda_api_id
  domain_name = aws_apigatewayv2_domain_name.lambda[0].id
  stage       = "$default"
}

resource "cloudflare_record" "this" {
  zone_id = var.cloudflare_zone_id
  name    = var.name
  type    = "CNAME"
  content = var.on_lambda ? aws_apigatewayv2_domain_name.lambda[0].domain_name_configuration[0].target_domain_name : data.aws_lb.shared.dns_name
  proxied = var.proxied
  ttl     = 60 # seconds, so a switch takes effect quickly

  depends_on = [aws_apigatewayv2_api_mapping.lambda]
}
