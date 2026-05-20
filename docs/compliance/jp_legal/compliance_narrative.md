# Cyrenza — 日本の法律事務所向けコンプライアンス基準

**Status:** ドラフト (顧問弁護士による検証保留中 — outside Japanese counsel
review pending before customer distribution)
**Draft date:** 2026年5月
**対象範囲:** 日本弁護士連合会 (日弁連 / JFBA) + 各単位弁護士会 (東京弁護士会、
第一東京弁護士会、第二東京弁護士会、大阪弁護士会、その他) に登録された日本の弁護士、
外国法事務弁護士 (外弁 / Gaiben) 制度に基づく外国法弁護士
**Audience:** クライアント事務所の最高情報セキュリティ責任者 (CISO)、個人情報
保護管理者 (DPO)、代表パートナー、コンプライアンスオフィサー、AI ソリューションを
評価する社内弁護士、外部監査人

---

## 1. エグゼクティブサマリー

本書は、Cyrenza が日本の弁護士及び法律事務所が AI プラットフォームを使用して
クライアントに法的サービスを提供する際の規制及び職業倫理上の要件に対する
コンプライアンス姿勢を記述するものです。

Cyrenza は、業界別 (法律、金融、商業不動産、住宅不動産、保険、コンサル
ティング、マーケティング、業務運営) に専門化された 187 以上のスペシャリスト
エージェントを備えた SaaS 生成 AI プラットフォームを提供します。本書は法律
業界における日本市場を対象としています。

**規制及び職業倫理上の参照フレームワーク:**

1. **弁護士法 (昭和 24 年法律第 205 号)** — 弁護士業務を規律する基本法
2. **弁護士職務基本規程 (日弁連規程)** — 弁護士の職務上の基本ルール
3. **個人情報の保護に関する法律 (APPI / 個人情報保護法 — 平成 15 年法律第 57 号、
   2020 年改正、2022 年 4 月施行)** — 個人情報保護フレームワーク
4. **犯罪による収益の移転防止に関する法律 (犯収法 — 平成 19 年法律第 22 号)** —
   AML 法の弁護士分野への適用
5. **会社法 (平成 17 年法律第 86 号)** — クライアント受任業務における関連参照
6. **金融商品取引法 (FIEA / 金商法 — 昭和 23 年法律第 25 号、2006 年大改正)** —
   金融分野関連
7. **EU AI 法 2024/1689 — 自主的整合**: 日本は AI 戦略 2024 + AI ホワイト
   ペーパー + 関連ガイドラインの段階的展開を進めており、現在は柔軟なソフト
   ロー アプローチを採用していますが、EU AI Act 同等の規制が将来的に進化する
   見込みです。
8. **刑法第 134 条** — 弁護士の守秘義務違反に対する刑事制裁

---

## 2. 職業倫理フレームワーク (弁護士法 + 弁護士職務基本規程)

### 2.1 弁護士の基本的義務

**弁護士法第 1 条** + **弁護士職務基本規程**に基づき、日本の弁護士は以下の
義務を負います:

* **基本的人権の擁護と社会正義の実現** (弁護士法第 1 条)
* **独立性 (Independence)** — 個人的、財政的、又は第三者の利益から独立して
  業務を遂行
* **誠実、信義、公正、品位**
* **守秘義務 (秘密保持義務)**
* **依頼者に対する忠実義務**
* **裁判所及び法律事務に対する誠実義務**

Cyrenza はこれらの義務を尊重するよう設計されています: プラットフォームは
意思決定支援とコンテンツ作成のツールを提供し、弁護士の職業的判断を代替する
ことはありません。Cyrenza の支援を受けて生成された成果物は弁護士の業務である
と位置づけられ、職業上の責任は弁護士に帰属します。

### 2.2 守秘義務 (秘密保持義務 — Bengoshi-Zen-kan-i)

**弁護士法第 23 条** + **弁護士職務基本規程第 23 条**に基づき、日本の弁護士は
**強い守秘義務**を負います:

* 弁護士の業務上知り得た秘密の保持義務
* 業務終了後も継続する義務 (期間の制限なし)
* クライアントの同意がない限り開示禁止
* 例外: 弁護士法第 23 条但書 (特別の事由 — narrowly construed)

**証言拒絶権 (民事訴訟法第 197 条 + 刑事訴訟法第 105 条)** — 弁護士は
業務上知り得た秘密について証言を拒絶する権利を有します (顧問弁護士特権の
日本版)。

**刑事制裁:** **刑法第 134 条 (秘密漏示罪)** — 弁護士、医師、薬剤師、医薬品
販売業者等の正当な理由がない秘密漏示は、6 ヶ月以下の拘禁刑又は 10 万円以下
の罰金に処せられる (親告罪)。

**Cyrenza 利用への含意:**

1. **守秘義務を尊重する管轄区域でのホスティング** — Cyrenza は東京 (`ap-
   northeast-1`) 又は大阪 (`ap-northeast-3`) リージョンを日本のテナントの
   デフォルトとして提供し、その他のサポート対象リージョンへの選択も可能とします。
   これにより、日本の守秘義務と互換性のない管轄区域へのデータの露出を最小化します。

2. **事務所間の厳格なテナント分離 (multi-tenancy)** — 1 つの事務所のデータが
   他の Cyrenza クライアント事務所からアクセスされることはありません。技術的
   分離: PostgreSQL Row-Level Security + テナント別 Weaviate 分離 + テナント別
   暗号化。

3. **案件レベルの分離 (matter-level isolation)** — 同一事務所内において、
   Cyrenza は案件レベルのアクセス制御を提供し、利益相反のための内部倫理壁
   (China Walls) の実装を可能とします。

4. **基盤モデル訓練へのクライアントデータ不使用** — クライアント事務所のために
   Cyrenza が処理するデータは、基盤モデル (Anthropic Claude、OpenAI GPT、
   Google Gemini) の訓練又は改善には**決して**使用されません。各モデルプロ
   バイダーとの DPA (データ処理契約) で契約上担保。

5. **Cyrenza 職員のクライアントデータへのアクセス禁止** — Cyrenza 職員は、
   テクニカルサポートのためのクライアントの明示的な要請がある場合を除き、
   クライアントの業務データにアクセスしません。すべての介入は不変の監査
   ログに記録されます。

6. **エンドツーエンド暗号化** — データは保存時 (AES-256) 及び転送時 (TLS 1.3)
   に暗号化されます。鍵は KMS で管理され、定期的にローテーションされます。

### 2.3 利益相反

**弁護士法第 25 条** + **弁護士職務基本規程第 27, 28 条**は、弁護士が
利益相反のあるクライアントを代理することを禁止します (情報を完全に開示した
うえでの依頼者の同意がない限り)。

Cyrenza は利益相反管理を支援:

* **ネイティブな倫理壁メカニズム**
* **競合チェック** — `legal-conflict-checker` エージェントが、クライアント
  + 案件データベースを参照する競合レポートを生成
* **不変の監査ログ** (案件横断アクセス)
* **事務所管理者による検証** (壁解除時)

### 2.4 日本弁護士連合会 (日弁連) + 単位弁護士会の AI に関する立場

**日弁連 (Japan Federation of Bar Associations)** は、AI の利用に関する
ガイダンスを発行しています:

* **弁護士業務における AI 利用に関する基本方針 (2024 年策定中)** — 能力義務 +
  検証 + 監督 + 顧客への情報提供を強調

主な原則:

* **能力義務 (弁護士職務基本規程第 35 条)** — AI を利用する弁護士は、その
  限界を理解し、生成物 (判例引用、条文引用、法的分析) を体系的に検証する必要が
  あります
* **依頼者への情報提供義務** — AI ツールの利用について依頼者に告知 (新たな
  プラクティス、ガイダンス整備中)
* **慎重義務** — 人間的判断を要するタスク (交渉、口頭弁論、戦略的助言) を
  AI に委任しない
* **生成物の体系的な検証** — AI 生成物を依頼者向け業務に組み込む前に、弁護士は
  すべての生成物を再読し検証する義務がある

Cyrenza はコンプライアンスを促進する技術的措置を統合:

* **自動レビューエージェント (artifact reviewer)** — 各成果物は、特化した
  レビューエージェント (例: M&A 取引における `system-reviewer-legal-
  transactional`) が、コヒーレンス、引用、品質リスクを配信前にチェック
* **来歴マーカー (PROV markers)** — 成果物におけるすべての事実主張は、ソース
  (クライアント文書、判例調査、事務所ナレッジベース) にリンクされ、弁護士が
  即座に検証できます
* **信頼性表示 (confidence indicators)** — Cyrenza は信頼性のあるソース
  なしで生成された箇所、又は推定に基づく箇所を視覚的に表示

---

## 3. 個人情報保護 (個人情報保護法 / APPI)

### 3.1 一般的フレームワーク

Cyrenza は、サービス提供の枠組みにおいて個人情報を処理します。当社は、
APPI の意味における**個人情報取扱事業者**として、APPI の意味における
**個人情報取扱事業者**であるクライアント事務所のために、**個人データの
取扱いの委託**を受けて行為します。

**処理の法的基盤:**

* 契約の履行 (利用目的の特定 — APPI 第 17 条)
* 法的義務の遵守 (APPI 第 27 条)
* オプトイン同意 (要配慮個人情報の処理に必要 — APPI 第 17 条第 2 項)

### 3.2 処理対象データのカテゴリー

* **ユーザー識別データ** — 氏名、メールアドレス、職位、事務所
* **顧客から委託された業務データ** — 法律文書、ノート、分析、依頼者との
  コミュニケーション、訴訟関連書類 (一部は第三者の個人情報を含む可能性)
* **技術データ** — アクセスログ、パフォーマンスメトリクス

**要配慮個人情報** (APPI 第 2 条第 3 項) — 健康、犯罪歴、人種、信条等。
取扱いに本人の同意が必要 (APPI 第 17 条)。

### 3.3 データの保管場所 + 国際移転

**日本事務所向けに利用可能なリージョン:**

* **東京** — `ap-northeast-1` (日本テナント向けのデフォルト)
* **大阪** — `ap-northeast-3` (オプション)
* **シンガポール** — `ap-southeast-1` (オプション)
* **シドニー** — `ap-southeast-2` (オプション)
* **香港** — `ap-east-1` (オプション)

**国外への移転 (APPI 第 28 条):**

APPI 第 28 条 — 個人データの国外提供は以下のいずれかを満たすことが必要:
* 同等水準国であることを認められた国又は地域 (EU + 英国 + その他指定国)
* 提供先が個人情報取扱事業者に求められる措置を講じている (契約等)
* 本人の同意

Cyrenza は、デフォルトでクライアント事務所のデータを日本国内 (`ap-
northeast-1` 東京) に保持することを約束します。クロスボーダー AI 推論は
デフォルトで無効化され、テナントパラメータ `cross_border_inference_consent`
でオプトインで有効化可能です。基盤モデルプロバイダーには契約上の要件として
APPI 第 28 条コンプライアンスの責任を課しています。

### 3.4 本人の権利

* **開示請求** (APPI 第 28 条) — 30 日以内に対応; Cyrenza GDPR エクスポート
  エンドポイントは APPI 開示請求にも対応
* **訂正請求** (APPI 第 29 条) — 30 日以内に対応
* **利用停止請求** (APPI 第 30 条) — 30 日以内に対応 (2020 年改正で拡大)
* **第三者提供記録の開示請求** (APPI 第 28 条第 3 項 — 2020 年改正)

### 3.5 安全管理措置 (APPI 第 23 条 + 個人情報保護委員会ガイドライン)

* **暗号化** — 保存時 AES-256; 転送時 TLS 1.3; 鍵ローテーション 90 日
* **仮名加工** — 技術的に可能な範囲で
* **可用性** — SLA 99.9%; 日次バックアップ; PRA 年次テスト
* **セキュリティテスト** — 四半期ごとの外部認定第三者によるペネトレーション
  テスト; 年次 SOC 2 Type II 監査; ISO 27001 + ISO 27018 認証
* **侵入検知** — 24/7 SIEM + 専属 SOC チーム
* **インシデント管理** — 文書化された手順 + PPC への 72 時間以内の通知 +
  クライアント事務所への 24 時間以内の通知

### 3.6 漏えい等通知義務 (APPI 第 26 条 — 2020 年改正で導入)

2020 年改正により、漏えい等の通知義務が新設 (2022 年 4 月施行):

* 個人情報保護委員会への報告 (速報 3-5 日以内 + 確報 30 日以内 / 60 日以内
  for cybercrime cases)
* 本人への通知 (該当者通知 — 必要な場合)

Cyrenza は以下を約束:
* PPC への 72 時間以内の速報
* クライアント事務所への 24 時間以内の通知
* 影響を受ける本人への通知 (事務所の指示に基づく)

### 3.7 個人情報保護委員会 (PPC)

監督機関は **個人情報保護委員会 (PPC)** であり、内閣府の外局として設置
されています。本部は東京、霞が関にあります。罰則: 最大 1 億円 (法人) +
個人 1 年以下の拘禁刑 + 100 万円以下の罰金。

Cyrenza は PPC との完全な協力を行います。クライアント事務所は、Cyrenza
との紛争において PPC に苦情を申し立てる権利を保有します。

---

## 4. 犯罪収益移転防止法 (犯収法) — 弁護士分野の AML

### 4.1 日本の弁護士に適用される枠組み

日本の弁護士は、以下の状況で**犯罪による収益の移転防止に関する法律 (犯収法)**
に基づく AML / CFT 義務に服します (犯収法第 4 条第 4 項):

* 不動産の売買
* 法人 (会社、組合、信託等) の設立、管理、又は運営
* 信託の設立、管理、又は運営
* 投資信託、ファンドの設立、管理、又は運営
* 法人の議決権、株式、出資の売買

監督機関は**日本弁護士連合会 (日弁連)** であり、疑わしい取引の届出は
**金融庁 - 日本版 FIU (Financial Intelligence Unit Japan / JAFIC -
Japan Financial Intelligence Center)** に行います (日弁連を通じて所属
弁護士会経由で実施)。

### 4.2 Cyrenza の AML コンプライアンスへの貢献

* **クライアント本人確認 (KYC)** — `legal-client-onboarding` エージェントが、
  標準的な確認 (PEP、サンクション、EU + ONU 制裁リスト) を組み込んだ KYC
  ファイルを構造化して生成
* **リスク評価** — クライアントの AML リスク分類 (低 / 標準 / 高) のための分析
  ツール
* **デューデリジェンスの記録** — 各実施されたデューデリジェンスについての監査
  証跡の自動作成
* **サンクションスクリーニング** — 統合制裁リストとの統合 (JFSA、OFAC、ONU)

**重要:** Cyrenza は、犯収法第 8 条の意味における疑わしい状況の判断について、
弁護士の判断を代替するものではありません。JAFIC への疑わしい取引の届出は、
弁護士の判断によるものであり続けます (日弁連 + 単位弁護士会の Practice
Direction の枠組みのもとでフィルタリング)。

### 4.3 AML データの保存

犯収法第 7 条の規定に従い、弁護士は依頼者本人確認関連書類及び取引記録を**業務
関係終了から 7 年間**保存する義務があります (本邦の他の AML 規制と整合)。

Cyrenza は、KYC ファイル + AML デューデリジェンス書類について、自動的に 7 年間
の保存期間を構成し、早期削除に対するロックを実装します。

---

## 5. AI ガバナンス (日本の枠組み)

### 5.1 Cyrenza への適用

日本は EU AI Act 同等の拘束力のある規制をまだ持っていませんが、包括的な
自主的 + セクター別フレームワークを有します:

* **AI 戦略 2024** + **AI 利活用ガイドライン** (経済産業省 + 総務省)
* **金融機関における AI 利用ガイドライン** (金融庁) — 金融サービス
* **個人情報保護法 + AI に関するガイドライン** (PPC)
* **AI ホワイトペーパー** (内閣府 AI 戦略会議) — 最近の更新
* **AI 推進法 / 利活用促進法** (進行中の議論 — 2025 年施行予定)

**Cyrenza の分類:** 基盤モデル統合者として機能する汎用 AI (GPAI) システム。
Cyrenza は日本の AI ガバナンスフレームワークへのコンプライアンスを実証します。

### 5.2 顧客への情報提供義務

利用者事務所のために:
* 推奨: 業務委任契約書又は委任契約条項に AI ツールの業務での利用を明記する記述
  を含める (日弁連ガイダンスに沿った最善のプラクティス)
* モデル記述は Cyrenza サービス契約で利用可能

---

## 6. 認証及び監査

* **SOC 2 Type II** — 年次監査; 報告書は NDA に基づき提供
* **ISO 27001:2022** — 現行
* **ISO 27018:2019** — 現行
* **ISMS 適合性評価制度** — 日本の情報セキュリティ管理システム認証
* **PrivacyMark (P マーク)** — 一般財団法人日本情報経済社会推進協会 (JIPDEC)
  認証 — 取得目標 2027 年第 1 四半期
* **金融機関対応** — 金融庁ガイドライン (Cyber Security Guidelines for
  Financial Institutions) との整合
* **四半期ペネトレーションテスト** — 外部認定第三者
* **年次 ISO 27001 + 27018 監査** — 認定された認証機関

---

## 7. 統制姿勢

### 7.1 ガバナンス

* セキュリティ運営委員会 — 四半期
* 文書化された情報セキュリティポリシー + 年次見直し
* 適切な利用ポリシー + 年次必須トレーニング

### 7.2 アイデンティティ + アクセス管理

* Cyrenza コントロールプレーンへの SSO 必須
* 管理者用 MFA 必須
* 最小権限原則
* 四半期ごとのアクセス権限レビュー
* 雇用関係終了から 1 時間以内の取消

### 7.3 データ保護

* 保存時 AES-256 暗号化 (KMS、90 日ローテーション)
* 転送時 TLS 1.3 最低
* ログ内の機密識別子のトークン化
* 開発 + テスト用の匿名化 / 仮名化

### 7.4 顧客の機密性

* 厳格な multi-tenancy — PostgreSQL Row-Level Security + テナント別
  Weaviate 分離 + テナント別暗号化
* 案件別分離 (オプション)
* 明示的なオプトインなしの「クライアントデータ上の機械学習」なし

### 7.5 倫理壁 (Ethical Walls)

* マルチプラクティス事務所のためのネイティブメカニズム
* 案件横断アクセスの不変監査ログ
* 壁解除のための事務所管理者による検証

### 7.6 インシデント管理

* 文書化された対応計画 + 年次テスト
* 24/7 SOC チーム
* 通知 SLA: 24 時間 (事務所) / 72 時間 (PPC) / 即時 (< 4 時間) — 重大な
  インシデント

### 7.7 監査 + ジャーナリング

* アクセスログ 12 ヶ月 (要請に応じて 7 年まで延長可)
* 重要な管理操作の不変ログ (write-once)
* API 経由でクライアント事務所がエクスポートをアクセス可能
* SIEM によるリアルタイムアラート異常検知

---

## 8. 契約上の表明及び保証

クライアント事務所との Master Service Agreement (MSA) において、Cyrenza は
以下を表明、保証します:

1. **規制コンプライアンス** — APPI、犯収法、適用される日本及び国際的な規制を
   遵守
2. **ホスティング** — 事務所のデータは選択されたリージョン (デフォルト日本)
   に保管され、明示的合意なしに国外に移転されない
3. **データの再利用なし** — 事務所のデータは基盤モデルの訓練、Cyrenza の他の
   事務所向け改善に使用されない (明示的なオプトインなしに)
4. **下請業者** — リスト + 変更の事前通知
5. **クライアント監査** — 年次の現地又はリモート監査の権利
6. **可逆性** — 標準形式 (JSON / CSV / DOCX) でのデータ返却を保証; 返却後
   30 日以内の完全削除
7. **責任制限** — Cyrenza は SaaS B2B 標準 (典型的には 12 ヶ月分の料金) に
   応じた責任を負う; 守秘義務違反 + 個人情報違反については上限なし (不可抗力
   事由を除く)
8. **職業保険** — 賠償責任保険 + サイバー + 個人情報漏えい保険を市場標準
   に応じた水準で維持

---

## 9. 顧問弁護士による検証チェックリスト (DRAFT review)

| # | 確認事項 | 状況 |
|---|---|---|
| 1 | 弁護士法 + 弁護士職務基本規程の参照の正確性 (条文番号、内容) | 検証保留 |
| 2 | 守秘義務の刑法第 134 条 + 民事訴訟法第 197 条との整合性 | 検証保留 |
| 3 | 日弁連の AI に関する最近の立場との整合性 | 検証保留 |
| 4 | 犯収法の閾値 + タイムラインの正確性 | 検証保留 |
| 5 | Cyrenza の利用について、データ取扱いの構造の確認 (個人データの取扱いの委託) | 検証保留 |
| 6 | PPC 通知手順の遵守 (72 時間 + 事務所 24 時間) | 検証保留 |
| 7 | 国外提供フレームワーク (APPI 第 28 条) との整合性 | 検証保留 |
| 8 | 業務委任契約での AI 利用の明記についての推奨事項の妥当性 | 検証保留 |
| 9 | AML 保存期間 (7 年) の妥当性 (他の日本の AML 規制との整合性) | 検証保留 |
| 10 | JAFIC + 日弁連経由のフィルタリング手順の遵守 | 検証保留 |
| 11 | 認証 (PrivacyMark + ISMS 認証目標) の妥当性 | 検証保留 |
| 12 | MSA 契約条項の妥当性 (責任制限、保険) | 検証保留 |
| 13 | 日本の AI ガバナンスフレームワーク (AI 戦略 2024 + AI 利活用ガイドライン) との整合性 | 検証保留 |
| 14 | 可逆性手順の妥当性 (30 日削除 vs 弁護士会要件) | 検証保留 |
| 15 | 国境を越えた特権保護 (特に日本 - 米国データフロー) の妥当性 | 検証保留 |
| 16 | 外国法事務弁護士 (外弁 / Gaiben) 制度の関連性 (国際法律事務所向け) | 検証保留 |
| 17 | 会社法及び金商法 (FIEA) の整合性 (クライアントオンボーディング業務向け) | 検証保留 |

---

## 10. 附属資料

### 附属資料 A — 用語集

* **JFBA** — 日本弁護士連合会 (Japan Federation of Bar Associations)
* **APPI** — 個人情報の保護に関する法律
* **PPC** — 個人情報保護委員会
* **JAFIC** — Japan Financial Intelligence Center (日本版 FIU)
* **犯収法** — 犯罪による収益の移転防止に関する法律
* **DPO** — データ保護責任者 (Data Protection Officer)
* **DPA** — Data Processing Agreement / データ処理契約
* **PrivacyMark / P マーク** — JIPDEC (一般財団法人日本情報経済社会推進
  協会) 認証
* **ISMS** — Information Security Management System (情報セキュリティ
  管理システム)
* **JFSA** — Japan Financial Services Agency (金融庁)
* **JFTC** — Japan Fair Trade Commission (公正取引委員会)
* **METI** — Ministry of Economy, Trade and Industry (経済産業省)
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment

### 附属資料 B — 連絡先

* **Cyrenza DPO** — DPA で通知
* **Cyrenza セキュリティチーム** — 契約-枠組みで通知
* **緊急手順 (セキュリティインシデント)** — DPA で通知される 24/7 ホットライン

---

## English Summary

This document is the Japanese Legal compliance narrative for Cyrenza,
the AI platform serving Japanese law firms registered with the Japan
Federation of Bar Associations (JFBA / Nichibenren) + member bar
associations.

**Frameworks addressed:**

1. **Profession of bengoshi** — Lawyers Act 1949 (Bengoshi-hou); Code
   of Professional Conduct of Lawyers (JFBA Rules); foreign-law
   solicitor (Gaiben) regime for international firms
2. **Professional secrecy (bengoshi-zen-kan-i)** — Article 23 Lawyers
   Act + Article 23 JFBA Code of Conduct + Article 134 Criminal Code
   (criminal sanction: up to 6 months prison or ¥100,000 fine for
   wrongful disclosure of client secrets); Article 197 Code of Civil
   Procedure + Article 105 Code of Criminal Procedure (right to refuse
   testimony — Japanese equivalent of legal professional privilege)
3. **Data protection** — APPI (Act on Personal Information Protection,
   Law No. 57 of 2003, fully amended 2020 effective 2022); PPC
   (Personal Information Protection Commission) supervisory authority;
   72-hour breach notification to PPC + 24-hour to client firms
4. **AML** — Crime Prevention Money Laundering Act (Han-shu-hou); JAFIC
   (Japan Financial Intelligence Center) reporting via JFBA
   intermediation; 7-year retention of CDD documents
5. **AI governance** — voluntary frameworks: AI Strategy 2024, AI
   Utilization Guidelines (METI + MIC), JFSA AI Guidelines for
   financial services, PPC AI Guidance; pending AI Promotion Act
   (anticipated 2025)
6. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019,
   ISMS certification, PrivacyMark (P-Mark) target Q1 2027

**Japan-specific notes:**

* Japan's right to refuse testimony is similar to common-law legal
  professional privilege but rooted in different historical tradition
* Strong focus on relational data confidentiality (cross-shareholdings,
  keiretsu relationships) influences privilege practice
* No mandatory AI Act-equivalent; Japan opts for "soft law" voluntary
  framework with sector-specific guidance
* Foreign-law solicitor (Gaiben) regime allows foreign lawyers to
  practice qualifying foreign law in Japan; Cyrenza supports both
  bengoshi and Gaiben workflows
* Major US technology companies (Apple, Google, Microsoft, Amazon)
  have substantial Japan operations; Japanese-language documentation
  + culturally appropriate AI behavior important

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for conflict-of-interest
  management
* Default hosting in `ap-northeast-1` (Tokyo); Osaka (`ap-northeast-3`)
  + Singapore + Hong Kong + Sydney as options
* Cross-border AI inference disabled by default; opt-in
* Foundation model providers contractually prohibited from using tenant
  data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Hosting commitment in chosen region; no transfer outside Japan without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza
  itself)
* Annual client right-to-audit
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for professional
  secrecy + personal data breaches

**Status:** DRAFT — outside Japanese counsel review pending. Verification
checklist (17 items) provided in section 9 (in Japanese).

**Date:** May 2026
