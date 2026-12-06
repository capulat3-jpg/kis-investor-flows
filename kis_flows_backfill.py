#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KIS 모의계좌 수급 백필 스크립트 — 사용자 PC에서 실행 (MODE: PAPER, 읽기 전용)

목적: EV 데스크 v2 수급 가설(H1~H3) 검증을 위해, 유니버스 90개 한국 종목의
종목별 투자자(개인/외국인/기관) 일별 순매수 데이터를 한 번에 받아 CSV로 저장한다.
주문/매매 API는 일절 호출하지 않는다. 조회 전용이다.

준비물 (PC에서, 한 번만):
  1) KIS Developers (https://apiportal.koreainvestment.com) 접속
     → 모의계좌를 선택해 앱키(App Key)와 앱시크릿(App Secret) 발급
     → 앱시크릿은 발급 직후 한 번만 화면에 표시되니 꼭 복사해 둘 것
  2) Python 3.9+ 설치 (https://www.python.org) — 별도 패키지 설치 불필요 (표준 라이브러리만 사용)
  3) 이 스크립트와 kr.csv(유니버스 90종목)를 같은 폴더에 둘 것

실행 (PowerShell):
  $env:KIS_APPKEY="발급받은 앱키"
  $env:KIS_APPSECRET="발급받은 앱시크릿"
  python kis_flows_backfill.py --universe kr.csv
  # 한 종목만 테스트: python kis_flows_backfill.py --universe kr.csv --test 005930

  키는 환경변수로만 읽고, 파일·화면·로그 어디에도 출력하지 않는다.
  완료되면 폴더에 flows_kis_YYYYMMDD_HHMM.csv 가 생긴다. 그 CSV만 Muse에게 보내면 된다.

데이터 설명:
  - 출처: KIS Open API, 종목별 투자자매매동향 (TR FHKST01010900, inquire-investor)
  - 모의 도메인: openapivts.koreainvestment.com:29443 (실전 도메인이 아님)
  - 일자별 시계열이 한 번에 내려온다. 단, 당일 데이터는 장 종료 후 제공되므로
    오전에 실행하면 전 거래일까지가 마지막 행이다.
  - 한 번의 호출로 몇 일치가 내려오는지는 종목마다 다를 수 있다.
    스크립트 마지막 요약에서 종목별 행 수와 날짜 범위를 출력하니 꼭 확인할 것.
    행 수가 짧으면(예: 100일 미만) 백테스트 기간이 그만큼 짧아진다.
  - 시장 구분 코드: KOSPI=J, KOSDAQ=Q (KIS FID_COND_MRKT_DIV_CODE)
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

MOCK_BASE = "https://openapivts.koreainvestment.com:29443"
TOKEN_PATH = "/oauth2/tokenP"
INVESTOR_PATH = "/uapi/domestic-stock/v1/quotations/inquire-investor"
TR_ID = "FHKST01010900"

MARKET_CODE = {"KOSPI": "J", "KOSDAQ": "Q"}

# 저장할 컬럼: 날짜, 종목 식별, 개인/외국인/기관 순매수(수량·금액) + 매수/매도 금액(활동량 확인용)
FLOW_FIELDS = [
    "frgn_ntby_qty", "frgn_ntby_tr_pbmn", "frgn_shnu_tr_pbmn", "frgn_seln_tr_pbmn",
    "orgn_ntby_qty", "orgn_ntby_tr_pbmn", "orgn_shnu_tr_pbmn", "orgn_seln_tr_pbmn",
    "prsn_ntby_qty", "prsn_ntby_tr_pbmn",
]


def fail(msg):
    print(f"[오류] {msg}", file=sys.stderr)
    sys.exit(1)


def get_token(appkey, appsecret):
    """모의계좌 토큰 발급 (24시간 유효)."""
    body = json.dumps({
        "grant_type": "client_credentials",
        "appkey": appkey,
        "appsecret": appsecret,
    }).encode("utf-8")
    req = urllib.request.Request(
        MOCK_BASE + TOKEN_PATH, data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        fail(f"토큰 발급 실패 (HTTP {e.code}): {e.read().decode('utf-8', 'replace')[:300]}")
    except Exception as e:
        fail(f"토큰 발급 실패: {e}")
    token = data.get("access_token")
    if not token:
        fail(f"토큰 발급 실패: {str(data)[:300]}")
    return token


def fetch_investor(token, appkey, appsecret, market_code, code, retries=3):
    """한 종목의 투자자별 일별 시계열을 받아온다. 실패하면 빈 리스트 + 사유 반환."""
    params = urllib.parse.urlencode({
        "FID_COND_MRKT_DIV_CODE": market_code,
        "FID_INPUT_ISCD": code,
    })
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "authorization": f"Bearer {token}",
        "appkey": appkey,
        "appsecret": appsecret,
        "tr_id": TR_ID,
        "custtype": "P",
    }
    req = urllib.request.Request(f"{MOCK_BASE}{INVESTOR_PATH}?{params}", headers=headers, method="GET")
    last_err = ""
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("rt_cd") != "0":
                last_err = f"rt_cd={data.get('rt_cd')} msg={data.get('msg1', '')[:200]}"
                time.sleep(1.0 * (attempt + 1))
                continue
            rows = data.get("output") or []
            return rows, ""
        except urllib.error.HTTPError as e:
            last_err = f"HTTP {e.code}"
            time.sleep(1.0 * (attempt + 1))
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:150]}"
            time.sleep(1.0 * (attempt + 1))
    return [], last_err


def main():
    ap = argparse.ArgumentParser(description="KIS 모의계좌 종목별 투자자 수급 백필 (읽기 전용)")
    ap.add_argument("--universe", default="kr.csv", help="유니버스 CSV 경로 (기본값: kr.csv)")
    ap.add_argument("--out", default=".", help="CSV 저장 폴더 (기본값: 현재 폴더)")
    ap.add_argument("--test", default="", help="한 종목 코드만 테스트 (예: 005930)")
    ap.add_argument("--sleep", type=float, default=0.4, help="호출 간 대기 초 (기본값: 0.4)")
    args = ap.parse_args()

    appkey = os.environ.get("KIS_APPKEY", "").strip()
    appsecret = os.environ.get("KIS_APPSECRET", "").strip()
    if not appkey or not appsecret:
        fail("환경변수 KIS_APPKEY / KIS_APPSECRET이 비어 있다.\n"
             "PowerShell에서 $env:KIS_APPKEY=\"...\" / $env:KIS_APPSECRET=\"...\" 로 설정한 뒤 다시 실행할 것.\n"
             "키는 발급 직후 화면에서만 보이니, KIS Developers에서 모의계좌 앱키를 먼저 발급받을 것.")

    tickers = []
    with open(args.universe, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            code = (row.get("code") or "").strip()
            market = (row.get("market") or "").strip()
            name = (row.get("name") or "").strip()
            if not code:
                continue
            if market not in MARKET_CODE:
                print(f"[건너뜀] {code} {name}: 시장 구분({market})이 KOSPI/KOSDAQ이 아님")
                continue
            tickers.append((code, name, market))
    if args.test:
        tickers = [t for t in tickers if t[0] == args.test]
        if not tickers:
            fail(f"테스트 종목 {args.test}이(가) 유니버스에 없음")
        print(f"[테스트 모드] {args.test} 1종목만 조회한다.")

    print(f"종목 {len(tickers)}개, 모의 도메인으로 조회한다. (주문 없음, 조회 전용)")
    token = get_token(appkey, appsecret)
    print("토큰 발급 완료.")

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_path = os.path.join(args.out, f"flows_kis_{stamp}.csv")
    n_ok, n_fail, n_rows = 0, 0, 0
    ranges = []
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "ticker", "name", "market"] + FLOW_FIELDS)
        for i, (code, name, market) in enumerate(tickers, 1):
            rows, err = fetch_investor(token, appkey, appsecret, MARKET_CODE[market], code)
            if err or not rows:
                print(f"[{i}/{len(tickers)}] {code} {name}: 실패 ({err or '빈 응답'})")
                n_fail += 1
                time.sleep(args.sleep)
                continue
            dates = []
            for r in rows:
                d = (r.get("stck_bsop_date") or "").strip()
                if not d:
                    continue
                dates.append(d)
                w.writerow([d, code, name, market] + [r.get(col, "") for col in FLOW_FIELDS])
            n_ok += 1
            n_rows += len(dates)
            if dates:
                ranges.append((min(dates), max(dates)))
            print(f"[{i}/{len(tickers)}] {code} {name}: {len(dates)}행 "
                  f"({min(dates) if dates else '-'}~{max(dates) if dates else '-'})")
            time.sleep(args.sleep)

    print("=" * 60)
    print(f"완료: {out_path}")
    print(f"성공 {n_ok}개 / 실패 {n_fail}개 / 총 {n_rows}행")
    if ranges:
        print(f"전체 날짜 범위: {min(r[0] for r in ranges)} ~ {max(r[1] for r in ranges)}")
    print("이 CSV를 Muse에게 보내면 H1~H3 백테스트를 돌린다.")
    print("키가 파일에 저장되지 않았는지 확인했으면, 환경변수는 그대로 두어도 된다.")


if __name__ == "__main__":
    main()
