# OneSlot

[English](README.md) | 日本語

[![CI](https://github.com/kengo-mashita/oneslot/actions/workflows/ci.yml/badge.svg)](https://github.com/kengo-mashita/oneslot/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.14+](https://img.shields.io/badge/python-3.14%2B-3776AB.svg)](https://www.python.org/)

ソフトウェアエンジニアリング学習のお供に特化した、強制力のあるシングルフォーカス TODO TUI & MCP サーバです。

![OneSlot TUI (Google Dark Theme)](docs/screenshot-dark.png)

<details>
<summary>プレビュー: Google Light テーマ（<code>m</code> キーで切替）</summary>

![OneSlot TUI (Google Light Theme)](docs/screenshot-light.png)

</details>

## コアルール（強制力）
- **1 フォーカススロット**: 同時に進行できるタスクは厳密に 1 件のみ（SQLite の部分ユニークインデックスで DB レベル保証）。
- **UP NEXT 上限（3/3）**: 待機キューは最大 3 件まで。満杯のときに新しいタスクを追加するには、現在のスロットを終わらせるか、既存キューを 1 件取り下げる必要があります。
- **完了の定義（DoD）ゲート**: すべてのタスクに具体的な DoD を設定し、全項目にチェックが入るまで完了できません。
- **アウトプット先必須**: すべての学習タスクに `Blog` / `GitHub` / `Local` のいずれかを指定します。
- **編集不可の History**: 完了（`done`）および理由付きで取り下げ（`dropped`）したタスクは History に永久保存され、TUI・MCP のどちらからも編集・削除できません。

## 使い方

```powershell
# TUI を起動（初回は空の DB で開始）
uv run oneslot

# DB が空の場合にサンプル学習タスクを投入して起動
uv run oneslot --seed

# 使用中の SQLite DB パスを確認
uv run oneslot db-path

# MCP サーバを起動（stdio 方式）
uv run oneslot mcp
```

> DB の保存先は `--db <path>` オプション、または環境変数 `ONESLOT_DB_PATH` で変更できます。

## キーバインド
- `1` / `2`: **Focus** タブと **History** タブの切替
- `a`: タスクを追加
- `e`: フォーカス中または待機キューのタスクを編集（History では無効）
- `t`: ストップウォッチの開始 / 一時停止
- `c`: フォーカス中タスクを完了（全 DoD 達成が必須）
- `d`: フォーカス中または待機キューのタスクを取り下げ（理由必須・History に記録）
- `s`: 待機キューで選択中のタスクをフォーカス開始（スロットが空のとき）
- `Shift+Up` / `Shift+Down`（または `K` / `J`）: UP NEXT の優先順を入れ替え
- `m`: Google Dark / Google Light テーマの切替
- `q`: 終了

## MCP クライアント設定例

```json
{
  "mcpServers": {
    "oneslot": {
      "command": "uv",
      "args": ["run", "--directory", "c:/workspaces/oneslot", "oneslot", "mcp"]
    }
  }
}
```

### 提供している MCP 機能
- **Tools (12種)**: `get_status`, `get_focus`, `list_queue`, `add_task`, `update_task`, `reorder_queue`, `start_task`, `check_dod`, `toggle_timer`, `complete_focus`, `drop_task`, `search_history`
- **Resources (2種)**: `oneslot://current`, `oneslot://history/recent`
- **Prompts (3種)**: `plan_task`, `verify_dod`, `draft_output`
