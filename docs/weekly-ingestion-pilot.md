# Weekly nflverse ingestion pilot

Build the dedicated importer image from the repository root.

```bash
docker build -f Dockerfile.ingestion -t nfl-weekly-ingestion:pilot .
docker run --rm nfl-weekly-ingestion:pilot --season 2024 --week 1 --validate-only
```

The image runs as a non-root user. Its build context contains the importer,
its dependencies, and the SQLAlchemy mappings. The default command selects
2024 regular-season week 1.

For the first manual ECS run, use the x86_64 Linux image in private ECR
repository `nfldevingestion` in N. Virginia. Set the task role to
`NFLdevtask` and the execution role to `NFLdevExecution`. Configure these
container environment variables:

| Variable | Value |
| --- | --- |
| `AWS_REGION` | `us-east-1` |
| `RAW_BUCKET` | `amzn-bucket227` |
| `DB_NAME` | `nfl_model_dev` |
| `DB_SECRET_ARN` | Full ARN of `nfl-model/dev/ingestion-db` |

The task reads the secret at runtime and verifies the PostgreSQL hostname
against the regional RDS CA bundle. Use the ingestion security group and
a subnet with outbound HTTPS access. For the first development run, an
internet-routed subnet and a task public IP supply that outbound access.

The upstream files are season and schedule releases. The importer archives
their original bytes under the selected week and uses their SHA-256 values
as object keys. Only that week's completed regular-season games and player
stats are written to PostgreSQL. Team codes serve as initial labels on a
fresh database. Anonymous source rows remain in the raw files. The pilot
covers player game stats and their foreign key dependencies. Team stints,
ratings, and scheduled refreshes are outside this pilot.

On an empty database, the source checked in Codespaces produced 16 games,
32 team-game rows and 1,040 player-game rows, with one anonymous row held
out. The local PostgreSQL verification covered repeated loads, a synthetic
stat correction, and rollback after a foreign-key failure.

## Kiro and AWS certification

Kiro is an optional development tool for this AWS workflow. Use it to draft
the ECS task configuration from the pilot requirements, review IAM policy
changes, and generate an ingestion smoke-test checklist. Review the proposed
changes and verify them against the actual AWS configuration before applying
them. [Kiro documentation](https://kiro.dev/docs/)

The AWS Certified Developer – Associate exam (DVA-C03), introduced on
December 1, 2026, lists Kiro in its exam guide. The pilot is a practical way
to exercise the guide's AI-assisted development skill (1.1.9) alongside
container deployment, permissions, and troubleshooting.
[AWS DVA-C03 exam guide](https://docs.aws.amazon.com/pdfs/aws-certification/latest/developer-associate-03/developer-associate-03.pdf#page=17)
· [AWS exam version comparison](https://docs.aws.amazon.com/aws-certification/latest/developer-associate-03/dva-03-comparison.html)
