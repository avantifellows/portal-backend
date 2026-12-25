# The role the "Deploy to ECS" workflow uses, through GitHub OIDC.
locals {
  github_environment = { staging = "Staging", prod = "Production" }[var.environment]
}

data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

data "aws_iam_policy_document" "deploy_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:avantifellows/portal-backend:environment:${local.github_environment}"]
    }
  }
}

resource "aws_iam_role" "deploy" {
  name               = "portal-backend-ecs-${var.environment}-deploy"
  description        = "GitHub OIDC: portal-backend ECS deploy (${local.github_environment} env)"
  assume_role_policy = data.aws_iam_policy_document.deploy_assume.json
}

data "aws_iam_policy_document" "deploy" {
  statement {
    sid       = "ReadOwnTerraformState"
    actions   = ["s3:GetObject"]
    resources = ["arn:aws:s3:::111766607077-dbservice-test-terraform-state/portal-backend/${var.environment}/terraform.tfstate"]
  }
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid = "PushPullOwnRepo"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
      "ecr:DescribeImages",
    ]
    resources = [aws_ecr_repository.this.arn]
  }
  statement {
    sid       = "RegisterOwnFamilyOnly"
    actions   = ["ecs:RegisterTaskDefinition"]
    resources = ["${aws_ecs_task_definition.this.arn_without_revision}:*"]
  }
  statement {
    sid       = "UpdateOwnServiceToOwnFamily"
    actions   = ["ecs:UpdateService"]
    resources = [aws_ecs_service.this.id]
    condition {
      test     = "ArnLike"
      variable = "ecs:task-definition"
      values   = ["${aws_ecs_task_definition.this.arn_without_revision}:*"]
    }
  }
  statement {
    sid       = "DescribeOwnService"
    actions   = ["ecs:DescribeServices"]
    resources = [aws_ecs_service.this.id]
  }
  statement {
    sid       = "PassOwnTaskRoles"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.task_execution.arn, aws_iam_role.task.arn]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "deploy" {
  name   = "deploy"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}
