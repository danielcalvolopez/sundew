resource "aws_ecr_repository" "repo" {
  for_each     = toset(["sundew-qa", "qa-sandbox", "shop"])
  name         = each.key
  force_delete = true
}

resource "aws_ecr_lifecycle_policy" "keep_last_5" {
  for_each   = aws_ecr_repository.repo
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep the last 5 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}
