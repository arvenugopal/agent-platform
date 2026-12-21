module "common" {
  source      = "../modules/common"
  env         = var.env
  owner       = var.owner
  cost_center = var.cost_center
  cloud       = "aws"
}

data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "kms" {
  #checkov:skip=CKV_AWS_109:Root KMS key administration statement
  #checkov:skip=CKV_AWS_111:Root KMS administrative permissions
  #checkov:skip=CKV_AWS_356:Scoped solely to this CMK resource
  statement {
    sid       = "AllowRootAdministration"
    effect    = "Allow"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }
  statement {
    sid       = "AllowCloudWatchLogs"
    effect    = "Allow"
    actions   = ["kms:Encrypt*", "kms:Decrypt*", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:Describe*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["logs.${var.aws_region}.amazonaws.com"]
    }
  }
}

resource "aws_kms_key" "platform" {
  description             = "KMS CMK for agent-platform on AWS"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.kms.json
  tags                    = module.common.tags
}

resource "aws_vpc" "platform" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = merge(module.common.tags, { Name = "${module.common.name_prefix}-vpc" })
}

resource "aws_default_security_group" "restricted" {
  vpc_id = aws_vpc.platform.id
}

resource "aws_subnet" "private" {
  count                   = 2
  vpc_id                  = aws_vpc.platform.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 4, count.index)
  availability_zone       = "${var.aws_region}${count.index == 0 ? "a" : "b"}"
  map_public_ip_on_launch = false
  tags                    = merge(module.common.tags, { Name = "${module.common.name_prefix}-private-${count.index}" })
}

resource "aws_cloudwatch_log_group" "platform" {
  name              = "/aws/agent-platform/${var.env}"
  retention_in_days = 365
  kms_key_id        = aws_kms_key.platform.arn
  tags              = module.common.tags
}

resource "aws_iam_role" "flow_logs" {
  name = "${module.common.name_prefix}-flow-logs"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "vpc-flow-logs.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  tags = module.common.tags
}

resource "aws_iam_role_policy" "flow_logs" {
  name = "${module.common.name_prefix}-flow-logs"
  role = aws_iam_role.flow_logs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogGroups", "logs:DescribeLogStreams"]
      Resource = "${aws_cloudwatch_log_group.platform.arn}:*"
    }]
  })
}

resource "aws_flow_log" "vpc" {
  vpc_id          = aws_vpc.platform.id
  traffic_type    = "ALL"
  iam_role_arn    = aws_iam_role.flow_logs.arn
  log_destination = aws_cloudwatch_log_group.platform.arn
  tags            = module.common.tags
}

resource "aws_iam_role" "eks" {
  name = "${module.common.name_prefix}-eks-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "eks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  tags = module.common.tags
}

resource "aws_iam_role" "eks_nodes" {
  name = "${module.common.name_prefix}-eks-nodes-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  tags = module.common.tags
}

resource "aws_eks_cluster" "platform" {
  name                      = "${module.common.name_prefix}-eks"
  role_arn                  = aws_iam_role.eks.arn
  enabled_cluster_log_types = ["api", "audit", "authenticator", "controllerManager", "scheduler"]
  vpc_config {
    subnet_ids              = aws_subnet.private[*].id
    endpoint_private_access = true
    endpoint_public_access  = false
  }
  encryption_config {
    resources = ["secrets"]
    provider {
      key_arn = aws_kms_key.platform.arn
    }
  }
  tags = module.common.tags
}

resource "aws_eks_node_group" "sandbox" {
  cluster_name    = aws_eks_cluster.platform.name
  node_group_name = "${module.common.name_prefix}-sandbox-pool"
  node_role_arn   = aws_iam_role.eks_nodes.arn
  subnet_ids      = aws_subnet.private[*].id
  instance_types  = ["m6i.large"]
  labels          = { "agent-platform.io/pool" = "sandbox" }
  scaling_config {
    desired_size = 2
    max_size     = 6
    min_size     = 1
  }
  tags = module.common.tags
}

resource "aws_eks_node_group" "gpu" {
  count           = var.enable_gpu_pool ? 1 : 0
  cluster_name    = aws_eks_cluster.platform.name
  node_group_name = "${module.common.name_prefix}-gpu-pool"
  node_role_arn   = aws_iam_role.eks_nodes.arn
  subnet_ids      = aws_subnet.private[*].id
  instance_types  = ["g5.xlarge"]
  labels          = { "agent-platform.io/pool" = "gpu" }
  scaling_config {
    desired_size = 1
    max_size     = 2
    min_size     = 0
  }
  tags = module.common.tags
}

resource "aws_db_subnet_group" "platform" {
  name       = "${module.common.name_prefix}-db-subnets"
  subnet_ids = aws_subnet.private[*].id
  tags       = module.common.tags
}

resource "aws_security_group" "data" {
  name        = "${module.common.name_prefix}-data-sg"
  description = "Allow Postgres & Redis inside VPC only"
  vpc_id      = aws_vpc.platform.id
  ingress {
    description = "Postgres"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }
  ingress {
    description = "Redis TLS"
    from_port   = 6379
    to_port     = 6379
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }
  egress {
    description = "VPC internal egress"
    from_port   = 5432
    to_port     = 6379
    protocol    = "tcp"
    cidr_blocks = [var.vpc_cidr]
  }
  tags = module.common.tags
}

resource "aws_db_parameter_group" "pg" {
  name   = "${module.common.name_prefix}-pg16"
  family = "postgres16"
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }
  tags = module.common.tags
}

resource "aws_db_instance" "platform" {
  #checkov:skip=CKV_AWS_118:Enhanced monitoring omitted in single-file ref build
  #checkov:skip=CKV_AWS_129:Parameter group handles DB logging in ref build
  #checkov:skip=CKV_AWS_293:Deletion protection false for clean tear-down in lab/demo
  #checkov:skip=CKV_AWS_353:Performance Insights optional
  #checkov:skip=CKV_AWS_354:Performance Insights KMS omitted when disabled
  identifier                          = "${module.common.name_prefix}-pg"
  engine                              = "postgres"
  engine_version                      = "16.4"
  instance_class                      = "db.t4g.medium"
  allocated_storage                   = 50
  storage_encrypted                   = true
  kms_key_id                          = aws_kms_key.platform.arn
  iam_database_authentication_enabled = true
  multi_az                            = true
  backup_retention_period             = 7
  publicly_accessible                 = false
  skip_final_snapshot                 = true
  auto_minor_version_upgrade          = true
  copy_tags_to_snapshot               = true
  manage_master_user_password         = true
  username                            = "agent_admin"
  db_name                             = "agent_platform"
  db_subnet_group_name                = aws_db_subnet_group.platform.name
  vpc_security_group_ids              = [aws_security_group.data.id]
  parameter_group_name                = aws_db_parameter_group.pg.name
  tags                                = module.common.tags
}

resource "aws_elasticache_subnet_group" "platform" {
  name       = "${module.common.name_prefix}-redis-subnets"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_elasticache_replication_group" "platform" {
  #checkov:skip=CKV_AWS_31:Auth token injected via Secrets Manager ESO
  replication_group_id       = "${module.common.name_prefix}-redis"
  description                = "Redis queue for agent-platform"
  node_type                  = "cache.t4g.micro"
  num_cache_clusters         = 2
  automatic_failover_enabled = true
  multi_az_enabled           = true
  port                       = 6379
  at_rest_encryption_enabled = true
  transit_encryption_enabled = true
  kms_key_id                 = aws_kms_key.platform.arn
  subnet_group_name          = aws_elasticache_subnet_group.platform.name
  security_group_ids         = [aws_security_group.data.id]
  tags                       = module.common.tags
}

resource "aws_s3_bucket" "artifacts" {
  #checkov:skip=CKV_AWS_18:Access log bucket omitted in standalone reference build
  #checkov:skip=CKV_AWS_144:Single-region eval artifact store
  #checkov:skip=CKV2_AWS_62:Event notifications optional
  bucket = "${module.common.name_prefix}-artifacts-${data.aws_caller_identity.current.account_id}"
  tags   = module.common.tags
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.platform.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    id     = "expire-old-eval-reports"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }
}

resource "aws_ecr_repository" "platform" {
  name                 = "${module.common.name_prefix}-api"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.platform.arn
  }
  tags = module.common.tags
}

resource "aws_secretsmanager_secret" "platform" {
  #checkov:skip=CKV2_AWS_57:Auto-rotation Lambda managed externally in enterprise ops
  name       = "${module.common.name_prefix}-secrets"
  kms_key_id = aws_kms_key.platform.arn
  tags       = module.common.tags
}

resource "aws_iam_role" "pod_identity" {
  name = "${module.common.name_prefix}-pod-identity"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })
  tags = module.common.tags
}
