resource "aws_security_group" "lightrag_sg" {
  name   = "${local.prefix}-lightrag-sg"
  vpc_id = aws_vpc.main.id

  ingress {
    description = "LightRAG REST API from VPC"
    from_port   = 9621
    to_port     = 9621
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${local.prefix}-lightrag-sg" }
}

resource "aws_iam_role" "lightrag_role" {
  name = "${local.prefix}-lightrag-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "lightrag_bedrock_efs" {
  name = "${local.prefix}-lightrag-policy"
  role = aws_iam_role.lightrag_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite"]
        Resource = aws_efs_file_system.bookstore_fs.arn
      }
    ]
  })
}

resource "aws_iam_instance_profile" "lightrag_profile" {
  name = "${local.prefix}-lightrag-profile"
  role = aws_iam_role.lightrag_role.name
}

resource "aws_instance" "lightrag" {
  ami                    = data.aws_ami.ubuntu_2404.id
  instance_type          = "m6i.xlarge"
  subnet_id              = aws_subnet.private_a.id
  vpc_security_group_ids = [aws_security_group.lightrag_sg.id]
  iam_instance_profile   = aws_iam_instance_profile.lightrag_profile.name
  key_name               = var.key_pair_name

  root_block_device {
    volume_size = 60
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = "${local.prefix}-lightrag-node" }
}