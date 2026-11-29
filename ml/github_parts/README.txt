These pieces are the original bytes of three files that are too large for one GitHub file.

From the repository root:

    python ml/restore_github_models.py

The command joins the pieces. It does not train a model.

- ml/artifacts/sentiment_bert/fine_tuned/model.safetensors
- ml/artifacts/sentiment_bert/best_checkpoint.pt
- ml/datasets/base_retail_gb_snappy.parquet
