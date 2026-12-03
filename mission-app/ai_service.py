import os
import time
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

_api_key = os.getenv("GEMINI_API_KEY")
_custom_model = (os.getenv("GEMINI_MODEL") or "").strip()

# 試すモデルの優先順位リスト
_BASE_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
]
_MODELS = ([_custom_model] + [m for m in _BASE_MODELS if m != _custom_model]) if _custom_model else _BASE_MODELS


def generate_mission(goal_title: str, goal_description: str = "") -> str:
    """目標をもとにAIが今日の小さなミッションを1つ生成して返す。

    503（混雑）のときは別のモデルに自動で切り替えて最大3回試みる。

    Args:
        goal_title:       目標のタイトル
        goal_description: 目標の詳細説明（省略可）

    Returns:
        ミッション内容の文字列。全て失敗した場合はフォールバックを返す。
    """
    if not _api_key:
        return f"「{goal_title}」に関連することを5分間だけやってみよう。"

    description_text = f"\n目標の詳細：{goal_description}" if goal_description else ""

    prompt = f"""あなたは習慣化をサポートするコーチです。
ユーザーの目標：「{goal_title}」{description_text}

この目標に向けて、今日1日でできる小さなアクションを1つ提案してください。

条件：
- 具体的で行動しやすい内容にする
- 所要時間は5〜30分程度
- 「〜をする」「〜を調べる」「〜を書く」のような動詞で終わる文にする
- 40文字以内
- ミッション本文だけを返す（説明や前置きは不要）"""

    client = genai.Client(
        api_key=_api_key,
        http_options=types.HttpOptions(timeout=20000),
    )

    for model in _MODELS:
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
            )
            mission = (response.text or "").strip()
            if len(mission) > 100:
                mission = mission[:100]
            if mission:
                print(f"AI生成成功（モデル: {model}）")
                return mission

        except Exception as e:
            err_str = str(e)
            if (
                "503" in err_str
                or "504" in err_str
                or "UNAVAILABLE" in err_str
                or "DEADLINE_EXCEEDED" in err_str
                or "timed out" in err_str.lower()
            ):
                # 混雑中またはタイムアウト時は次のモデルを試す
                print(f"モデル {model} が混雑中/タイムアウト。次を試します...")
                time.sleep(1)
                continue
            else:
                # その他のエラーはログに出してフォールバックへ
                print(f"AI生成エラー ({model}): {e}")
                break

    # 全モデル失敗時のフォールバック
    return f"「{goal_title}」に向けて、今日できることを1つ実行してみよう。"
