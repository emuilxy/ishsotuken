import os
from google import genai
from dotenv import load_dotenv

load_dotenv()  # .env ファイルから環境変数を読み込む

_api_key = os.getenv("GEMINI_API_KEY")


_model_name = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")


def generate_mission(goal_title: str, goal_description: str = "") -> str:
    """目標をもとにAIが今日の小さなミッションを1つ生成して返す。

    Args:
        goal_title:       目標のタイトル
        goal_description: 目標の詳細説明（省略可）

    Returns:
        ミッション内容の文字列。API呼び出し失敗時はフォールバックメッセージを返す。
    """
    if not _api_key:
        # APIキーが未設定の場合はダミーミッションを返す（開発中の動作確認用）
        return f"「{goal_title}」に関連することを5分間だけやってみよう。"

    description_text = f"\n目標の詳細：{goal_description}" if goal_description else ""

    prompt = f"""あなたは習慣化をサポートするコーチです。
ユーザーが設定した以下の目標に向けて、今日1日でできる小さなアクションを1つ提案してください。

【ユーザー目標】
タイトル: {goal_title}{description_text}

【提案の条件】
- 具体的で行動しやすい内容にする
- 所要時間は5〜30分程度
- 「〜をする」「〜を調べる」「〜を書く」のような動詞で終わる文にする
- 40文字以内
- ミッション本文だけを返す（説明や前置き、引用符などは不要）"""

    try:
        client = genai.Client(api_key=_api_key)
        response = client.models.generate_content(
            model=_model_name,
            contents=prompt,
        )
        mission = (response.text or "").strip()

        # 念のため長すぎる場合は切り詰める
        if len(mission) > 100:
            mission = mission[:100]

        if not mission:
            return f"「{goal_title}」に向けて、今日できることを1つ実行してみよう。"

        return mission

    except Exception as e:
        print(f"AI生成エラー: {e}")
        return f"「{goal_title}」に向けて、今日できることを1つ実行してみよう。"
