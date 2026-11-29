resource "aws_security_group" "postgres_sg" {
  name   = "${local.prefix}-postgres-sg"
  vpc_id = aws_vpc.main.id

  ingress {
    description = "PostgreSQL private VPC access"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  ingress {
    description = "SSH from VPC / Bastion"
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

  tags = { Name = "${local.prefix}-postgres-sg" }
}

resource "aws_iam_role" "postgres_role" {
  name = "${local.prefix}-postgres-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "postgres_ssm" {
  role       = aws_iam_role.postgres_role.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "postgres_profile" {
  name = "${local.prefix}-postgres-profile"
  role = aws_iam_role.postgres_role.name
}

resource "aws_instance" "postgres" {
  ami                    = data.aws_ami.ubuntu_2404.id
  instance_type          = "r6i.large"
  subnet_id              = aws_subnet.private_b.id
  vpc_security_group_ids = [aws_security_group.postgres_sg.id]
  iam_instance_profile   = aws_iam_instance_profile.postgres_profile.name
  key_name               = var.key_pair_name

  root_block_device {
    volume_size = 100
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = "${local.prefix}-postgres-node" }
}