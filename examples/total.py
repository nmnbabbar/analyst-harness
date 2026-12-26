import pandas as pd

tickets = pd.read_csv("/input/data0.csv")
pd.DataFrame({"total": [tickets["count"].sum()]}).to_parquet(
    "/work/result.parquet", index=False
)
