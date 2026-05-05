from modelscope.hub.snapshot_download import snapshot_download

cache_dir = r"G:\models\modelscope"

model_dir = snapshot_download(
    model_id="BAAI/bge-reranker-large",
    cache_dir=cache_dir,
)

print("下载完成，模型目录：", model_dir)