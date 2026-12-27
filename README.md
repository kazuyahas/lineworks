# LINE WORKS 社内申請ワークフロー

LINE WORKS と連携した社内申請・承認 Web アプリケーションです。FastAPI を中心に、申請フォーム、申請履歴、承認処理、管理者向けマスター整備を提供します。

> 本文は 2026-12-23 に OneDrive 上の `src.zip` に含まれる `src/app/` のコードを参照して作成した機能説明です。実行環境の設定値・秘密情報は掲載しません。

## 主な機能

| 機能 | 主な内容 | 入口 |
| --- | --- | --- |
| 休暇申請 | 有給・夏季・特別休暇・欠勤、半休に対応 | `/apply/leave` |
| 住所変更申請 | 新旧住所、住所形態、変更日、通勤経路変更の有無 | `/apply/address` |
| 氏名変更申請 | 変更前後の氏名、変更日、理由 | `/apply/name-change` |
| 通勤定期代変更届 | 電車・バス・交通用具の区間と金額、変更理由 | `/apply/commute` |
| 給与・賞与振込口座届 | 振込対象、銀行・支店・口座情報、適用日 | `/apply/bank` |
| 遅刻・早退届 | 対象日、所定・実際の時刻、理由 | `/apply/late-early/new` |
| 休日出勤申請 | 出勤日、勤務時間、休憩、振替休日、業務内容、理由 | `/apply/holidaywork` |

各申請は承認者・承認期限を指定して登録します。申請中（`PENDING`）の本人申請は、各機能の編集・取り下げ処理で扱います。

### 申請一覧と承認

- `/apply`：申請メニュー。申請機能と一覧への入口。
- `/apply/my`：本人の統合申請一覧。状態、期間、申請種類、休暇種類による絞り込みとページ送りに対応。
- `/apply/approvals`：統合承認一覧。状態、期間、申請種類、承認者などで検索可能。
- 担当承認者は承認・却下でき、承認済み／却下済みの処理を承認待ちに戻す操作も備えます。
- 状態は `PENDING`（申請中・承認待ち）、`APPROVED`（承認済み）、`REJECTED`（却下）、`WITHDRAWN`（取り下げ）を使用します。
- 本人承認は管理者に限って許可する共通ポリシーを使用します。単なる一覧表示権限と承認操作権限は区別されます。

### 管理者機能

- `/apply/admin/approvers`：管理者による承認者の追加・無効化・再有効化、および申請者ごとのデフォルト承認者設定。
- `/apply/hr/approved`：管理者向け承認済み申請一覧。詳細表示や期間検索を提供。
- `/admin/users`：管理者向け LINE WORKS ユーザー一覧。
- `workflow_admins`、`workflow_approvers`、`workflow_users`、`workflow_default_approvers` などのマスターテーブルを使用します。

### LINE WORKS 連携

- LINE WORKS ログインとセッション認証。
- Bot アクセストークンの取得・期限管理・バックグラウンド更新。
- Bot 固定メニューの登録と勤務開始・終了メニューの登録用エンドポイント。
- `/api/approvers` で有効な承認者一覧、`/api/default-approver` でログイン利用者のデフォルト承認者を取得。

## `app/` の構成

```text
src/
└── app/
    ├── main.py                    # FastAPI 起動、ミドルウェア、ルーター登録、health
    ├── approval_html.py           # 承認・却下フォームの共通 HTML
    ├── default_script_middleware.py # 申請フォーム見出し・共通スクリプト調整
    ├── core/
    │   └── database.py           # PostgreSQL 接続の共通化
    ├── routers/                   # 画面・API・申請ワークフロー
    ├── services/                  # 認証・Bot 連携など
    └── static/                    # CSS・JavaScript 等の静的ファイル
```

### 主要ルーターファイル

| ファイル | 役割 |
| --- | --- |
| `apply_menu_admin.py` | 申請メニューと管理者向けリンク |
| `application_list.py` | 本人の統合申請一覧 |
| `application_approvals.py` | 統合承認一覧、承認・却下、承認操作の取り消し |
| `leave_submit.py` / `leave_edit.py` / `leave_withdraw.py` | 休暇申請の登録・編集・取り下げ |
| `leave_halfday_ui.py` | 半休を含む休暇申請画面 |
| `address_submit.py` / `address_edit.py` / `address_withdraw.py` | 住所変更の登録・編集・取り下げ |
| `name_change_submit.py` / `name_edit.py` / `name_withdraw.py` | 氏名変更の登録・編集・取り下げ |
| `commute_new_ui.py` / `commute_workflow.py` | 通勤定期代変更の画面・ワークフロー |
| `bank_submit.py` / `bank_edit.py` / `bank_withdraw.py` | 口座届の登録・編集・取り下げ |
| `bank_lookup.py` | 銀行・支店コード照会 API のプロキシ |
| `late_early_workflow.py` | 遅刻・早退届のワークフロー |
| `holidaywork_workflow.py` | 休日出勤申請のワークフロー |
| `approver_maintenance.py` / `default_admin_page.py` | 承認者整備の更新処理と管理画面 |
| `default_approvers.py` / `approvers_api.py` | デフォルト承認者・承認者一覧 API |
| `self_approval_policy.py` | 本人承認の権限チェック |
| `hr_approved.py` / `hr_admin_access.py` | 承認済み申請の管理者閲覧と権限チェック |
| `oauth_login.py` | LINE WORKS ログイン |
| `admin_menu.py` / `admin_users.py` | Bot メニュー登録・ユーザー管理 |
| `apply_legacy_pages.py` | 旧 URL との互換性維持 |

## 技術構成

- **バックエンド**：Python / FastAPI / Starlette
- **データベース**：PostgreSQL（`psycopg`）
- **画面**：HTML / CSS / JavaScript
- **外部連携**：LINE WORKS OAuth・Bot API、銀行・支店照会 API
- **ホスティング**：Render
- **セキュリティ**：セッション認証、CSRF 検証、承認者権限チェック、銀行口座情報の Fernet 暗号化

## 主要設定

アプリケーションで参照する環境変数の例です。**実際の値や秘密鍵を Git に登録しないでください。**

| 環境変数 | 用途 |
| --- | --- |
| `DATABASE_URL` | PostgreSQL 接続先 |
| `SESSION_SECRET` | セッション署名用シークレット |
| `BANK_FERNET_KEY` | 銀行口座情報の暗号化・復号鍵 |
| `BANKCODEJP_API_KEY` | 銀行・支店検索 API キー |

LINE WORKS の認証・Bot 関連設定も実行環境で別途管理します。必要な変数名と起動コマンドは、導入先の `app/services/`、設定ファイル、Render 設定に合わせて確認してください。

## ヘルスチェック

- `GET /health`
- 正常応答：`{"status":"ok"}`

## テスト・運用状況

2026-12-23 時点の作業報告：

- 作業ブランチ：`refactor/cleanup-unused-routers`
- トークン関連テスト：**36 passed**
- 全 Python テスト：**138 passed**（既存の DeprecationWarning 1 件）
- Render 自動デプロイ：成功、実稼働確認：全項目 OK
- Render 実行コミット：`5999c513629fbc04a0b63352b6b262652640b1a2`
- **main ブランチには未マージ**

テストの再実行はリポジトリの依存関係・実行環境を準備したうえで行ってください。既存 URL と申請・承認動作の互換性を保つことを重視しています。

## 運用・保守上の注意

1. 本番データベースと暗号化キーをバックアップ・安全に管理すること。
2. 申請の状態遷移、担当承認者の権限、本人承認の管理者例外を変更する際は、互換性テストを実施すること。
3. 旧 URL のリダイレクト・ルート登録順序を変更する際は、既存リンクへの影響を確認すること。
4. `.pytest_cache/`、`__pycache__/`、秘密情報は Git 管理対象に含めないこと。
5. この README は機能概要です。DB 初期化手順・全環境変数・詳細 API 仕様を網羅する運用手順書ではありません。
