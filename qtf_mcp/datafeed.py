from time import time
import json
import logging
import os
from typing import Dict, List

import numpy as np
from pymsd import MsdConnection
import alpha as al

logger = logging.getLogger("qtf_mcp")

msd_host = os.environ.get("MSD_HOST", "")
stock_sector_data = os.environ.get("STOCK_TO_SECTOR_DATA", "confs/stock_sector.json")

if msd_host == "":
  logger.error("MSD_HOST is not set")
  raise ValueError("MSD_HOST is not set")


STOCK_SECTOR: Dict[str, List[str]] | None = None

def is_stock(symbol: str) -> bool:
  if symbol.startswith("SH6") or symbol.startswith("SZ00") or symbol.startswith("SZ30"):
    return True
  return False

def get_stock_sector() -> Dict[str, List[str]]:
  global STOCK_SECTOR
  if STOCK_SECTOR is None:
    with open(stock_sector_data, "r", encoding="utf-8") as f:
      STOCK_SECTOR = json.load(f)
  return STOCK_SECTOR if STOCK_SECTOR is not None else {}


def load_data_msd(
  symbol: str, n: int = 200, who: str = ""
) -> Dict[str, np.ndarray]:
  msd_conn = MsdConnection(msd_host)
  safe_symbol = symbol.replace("'", "''")

  if not is_stock(symbol):
    day = msd_conn.query(
      f"select * from stock_kline_1d where obj='{safe_symbol}' limit -{n}"
    )
    day_tbl = day.get(symbol, {}).get("stock_kline_1d")
    if day_tbl is None or day_tbl.rows == 0:
      return {}

    day_np = day_tbl.to_dict()
    data = {}
    data["DATE"] = day_np["ts"]
    data["OPEN"] = day_np["open"]
    data["HIGH"] = day_np["high"]
    data["LOW"] = day_np["low"]
    data["CLOSE"] = day_np["close"]
    data["CLOSE2"] = day_np["close"]  # raw price without adjustment
    data["VOLUME"] = day_np["volume"].copy()
    data["AMOUNT"] = day_np["amount"].copy()
    data["SECTOR"] = get_stock_sector().get(symbol, [])
    return data

  t1 = time()
  div_shares_n = (n // 20) + 1
  day_sql = (
    f"select * from stock_kline_1d where obj='{safe_symbol}' limit -{n};"
    f"select * from stock_dividend where obj='{safe_symbol}' limit -{div_shares_n};"
    f"select * from stock_shares where obj='{safe_symbol}' limit -{div_shares_n};"
  )
  day_tbl, _, _ = msd_conn.query_join(
    day_sql,
    base_table="stock_kline_1d",
    fill={"stock_dividend": "zero", "*": "backward"},
    base_obj=symbol,
  )
  t2 = time()
  logger.info(f"{who} fetch data cost {t2 - t1:.4f} seconds, symbols: {symbol}")

  if day_tbl.rows == 0:
    return {}

  day_np = day_tbl.to_dict()

  extra = msd_conn.query(
    f"select * from stock_financial where obj='{safe_symbol}' limit -20;"
    f"select * from stock_capital_flow where obj='{safe_symbol}' limit -60;"
  )
  obj_extra = extra.get(symbol, {})
  fin_tbl = obj_extra.get("stock_financial")
  fin_np = fin_tbl.to_dict() if fin_tbl is not None else {}

  cf_tbl = obj_extra.get("stock_capital_flow")
  capital_flow_np = cf_tbl.to_dict() if cf_tbl is not None and cf_tbl.rows > 0 else {}

  data = {}
  al.set_ctx(groups=1, flags=al.FLAG_SKIP_NAN)

  data["DATE"] = day_np["ts"]
  data["OPEN"] = al.FW_SPLIT(
    day_np["open"],
    day_np["dividend"],
    day_np["transfer_shares"],
    day_np["right_shares"],
    day_np["right_price"],
  )
  data["HIGH"] = al.FW_SPLIT(
    day_np["high"],
    day_np["dividend"],
    day_np["transfer_shares"],
    day_np["right_shares"],
    day_np["right_price"],
  )
  data["LOW"] = al.FW_SPLIT(
    day_np["low"],
    day_np["dividend"],
    day_np["transfer_shares"],
    day_np["right_shares"],
    day_np["right_price"],
  )
  data["CLOSE"] = al.FW_SPLIT(
    day_np["close"],
    day_np["dividend"],
    day_np["transfer_shares"],
    day_np["right_shares"],
    day_np["right_price"],
  )
  data["CLOSE2"] = day_np["close"]  # raw price without adjustment
  data["VOLUME"] = day_np["volume"].copy()
  data["AMOUNT"] = day_np["amount"].copy()
  data["DIVIDEND"] = day_np["dividend"].copy()
  data["TCAP"] = day_np["total_shares"]
  data["TCAP_A"] = day_np["tradable_a_shares"]
  data["NP"] = fin_np["f097"]
  data["MR"] = fin_np["f075"]
  data["EPS"] = fin_np["f000"]
  data["ROE"] = fin_np["f001"]
  data["NAVPS"] = fin_np["f003"]
  data["_DS_FINANCE"] = fin_np
  data["SECTOR"] = get_stock_sector().get(symbol, [])

  capital_flow_np.pop("ts", None)
  data.update(capital_flow_np)

  return data








if __name__ == "__main__":
  load_data_msd("SH600000", 200, "test")
