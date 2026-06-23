# Cyrenza — 日本のコンサルティングサービス事業者向けコンプライアンス基準 (戦略・経営・監査・税務・IT 助言業務)

**Status:** ドラフト (日本の弁護士法・公認会計士法・税理士法・個人情報保護法に
詳しい外部弁護士による検証保留中 — outside Japanese counsel review pending
before customer distribution)
**Draft date:** 2026年5月
**対象範囲:** Cyrenza プラットフォームの日本のコンサルティングサービス事業者
向けコンプライアンス姿勢 — 戦略・経営コンサルティングファーム (MBB スタイル
+ 専門ブティック); 公認会計士法上の監査法人 + 公認会計士事務所 (日本公認会計士
協会 / JICPA 登録); 税理士法上の税理士法人 + 税理士事務所 (日本税理士会連合会
/ 日税連 + 各税理士会); 弁護士法上の弁護士法人 + 法律事務所 (日本弁護士連合会
/ 日弁連 + 各単位弁護士会); 外国法事務弁護士 (外弁 / Gaiben) 制度に基づく
外国法弁護士法人 (国際コンサルティング事業者向け); 中小企業診断士事務所; HR
コンサルティング事業者; SI / IT コンサルティング事業者 (システムインテグ
レーター); 公共セクター向けコンサルティング事業者 (中央省庁・地方自治体・
独立行政法人向け)
**Audience:** コンサルティング事務所の代表パートナー / CEO / CISO / 個人情報
保護管理者 (DPO) / コンプライアンスオフィサー; AI ソリューションを評価する
社内弁護士; 外部監査人 (JICPA / 日税連 / 単位弁護士会 / FSA / SESC / JFTC);
公共調達官 (中央省庁 + 地方自治体)

---

## 1. エグゼクティブサマリー

本書は、Cyrenza が日本のコンサルティングサービス事業者が AI プラットフォーム
を使用してクライアント及び発注者に対して職業的成果物を作成する際の規制、
職業倫理及び契約上の義務に対するコンプライアンス姿勢を記述するものです。

Cyrenza は、業界別 (法律、金融、商業不動産、住宅不動産、保険、コンサル
ティング、マーケティング、業務運営) に専門化された 187 以上のスペシャリスト
エージェントを備えた SaaS 生成 AI プラットフォームを提供します。コンサル
ティング業界は、戦略メモランダム、市場参入分析、デューデリジェンスレポート、
組織再編所見、PMI (ポストマージャーインテグレーション) 計画、公共セクター
向け助言調査、規制影響評価、税務・監査ワーキングペーパー等を扱います。

**規制及び職業倫理上の参照フレームワーク:**

1. **弁護士法 (昭和 24 年法律第 205 号)** — 弁護士業務の独占規制; 第 72 条
   非弁護士による法律事務の取扱い等の禁止 (日本版 UPL); 罰則は 2 年以下の
   拘禁刑又は 300 万円以下の罰金
2. **弁護士職務基本規程 (日弁連規程)** — 弁護士の職務上の基本ルール;
   守秘義務、利益相反、品位保持
3. **外国弁護士による法律事務の取扱いに関する特別措置法 (外弁法 — 昭和 61 年
   法律第 66 号)** — 外国法事務弁護士 (外弁) 制度; 国際コンサルティング
   事業者の弁護士登録枠組み
4. **公認会計士法 (昭和 23 年法律第 103 号)** — 監査業務の独占規制 (第 47 条
   の 2); 監査法人制度 (第 34 条以下); 業務範囲、独立性、守秘義務
5. **税理士法 (昭和 26 年法律第 237 号)** — 税理士業務の独占規制 (第 52 条);
   税理士法人制度 (第 48 条の 18 以下); 税理士会への入会義務
6. **会社法 (平成 17 年法律第 86 号)** — 企業助言業務の関連参照
7. **民法 (2017 年改正、2020 年 4 月施行)** — 契約債権法、瑕疵担保責任改正
8. **個人情報の保護に関する法律 (APPI / 個人情報保護法 — 平成 15 年法律第 57 号、
   2020 年改正、2022 年 4 月施行)** — 個人情報保護フレームワーク; 個人情報
   保護委員会 (PPC) の監督
9. **犯罪による収益の移転防止に関する法律 (犯収法 — 平成 19 年法律第 22 号)**
   — AML 法の弁護士・公認会計士・行政書士・司法書士等への適用
10. **不正競争防止法 (平成 5 年法律第 47 号)** — 営業秘密保護 + 海外公務員
    贈賄 (第 18 条) 規制
11. **金融商品取引法 (FIEA / 金商法 — 昭和 23 年法律第 25 号、2006 年大改正)**
    — 金融分野関連助言業務
12. **金融庁ガイドライン (金融機関向けの総合的な監督指針 + 主要行等向けの
    総合的な監督指針 + 金融分野におけるサイバーセキュリティ強化に向けた
    取組方針)** — 金融機関向けの重要なアウトソーシングを構成する場合
13. **AI 戦略 2024 (内閣府)** + **AI 事業者ガイドライン (2024 年改定、
    METI + MIC + 個人情報保護委員会)** + **AI 利活用ガイドライン (METI)** —
    日本の AI ガバナンス枠組み (現在ソフトロー)
14. **政府調達協定 (GPA) + 政府調達に関する協定の実施に関する政令 +
    会計法** — 中央省庁調達

---

## 2. コンサルティング事業者向け職業規制フレームワーク

### 2.1 業務独占と無資格業務 (UPL 同等)

日本のコンサルティング事業者には 3 つの主要な業務独占フレームワークが適用
されます。

**(a) 弁護士業務の独占 — 弁護士法第 72 条**

弁護士法第 72 条は、弁護士又は弁護士法人でない者が、報酬を得る目的で訴訟
事件、非訟事件及び審査請求等の事件に関して、鑑定、代理、仲裁若しくは和解
その他の法律事務を取り扱い、又はこれらの周旋をすることを業とすることを
禁止しています (日本版 UPL)。**これは日本のコンサルティング業界において
特に厳格に適用されます — 経営コンサルタントが具体的な法的助言を提供する
ことは弁護士法違反となるリスクがあります。**

罰則: 2 年以下の拘禁刑又は 300 万円以下の罰金 (弁護士法第 77 条)。

**(b) 公認会計士業務の独占 — 公認会計士法第 47 条の 2**

公認会計士法第 47 条の 2 は、公認会計士又は監査法人でない者が公認会計士の
業務 (財務書類の監査・証明) を行うことを禁止しています。法定監査は監査
法人 + 公認会計士の独占業務です。

罰則: 2 年以下の拘禁刑又は 100 万円以下の罰金 (公認会計士法第 52 条)。

**(c) 税理士業務の独占 — 税理士法第 52 条**

税理士法第 52 条は、税理士又は税理士法人でない者が税理士業務 (税務代理、
税務書類の作成、税務相談) を行うことを禁止しています。

罰則: 2 年以下の拘禁刑又は 100 万円以下の罰金 (税理士法第 59 条)。

**Cyrenza 利用への含意:**

Cyrenza は弁護士、公認会計士、税理士のいずれでもありません。Cyrenza は
資格者である専門家が職業的成果物を作成する際の支援ツールです。職業倫理上
の責任 (内容、品質、適合性) は当該専門家にあります。

* デフォルトの免責表示: 「Cyrenza AI 支援により作成; 最終的な職業的判断
  及び責任は受任した専門家 / パートナーに帰属します」
* レビューエージェントが業務独占範囲に触れる出力をフラグ付けします (例:
  「この記述は具体的な法的判断を含みます — 弁護士による確認が必要です」
  又は「この記述は税務上の判断を含みます — 税理士のサインオフが必要です」)
* 国内専門家を有しない経営コンサルティングファームについては、AI 出力が
  弁護士法第 72 条に違反する法律事務の構成要素とならないよう、明示的な
  ガードレールが設けられています (Cyrenza は構造 + オプション + 弁護士に
  尋ねるべき質問を提示し、具体的な法律適用は提示しません)

### 2.2 守秘義務と職業倫理

**(a) 弁護士の守秘義務 (弁護士法第 23 条 + 弁護士職務基本規程第 23 条 +
刑法第 134 条)**

弁護士は強力な守秘義務を負います: 業務上知り得た秘密の保持義務は業務終了
後も継続し、刑法第 134 条 (秘密漏示罪) により刑事制裁の対象となります
(6 ヶ月以下の拘禁刑又は 10 万円以下の罰金、親告罪)。**証言拒絶権** (民訴
197 条 + 刑訴 105 条) も認められています。

**(b) 公認会計士の守秘義務 (公認会計士法第 27 条)**

公認会計士法第 27 条は、公認会計士に業務上知り得た秘密の保持義務を課して
おり、違反は懲戒処分の対象となります (公認会計士法第 30 条)。

**(c) 税理士の守秘義務 (税理士法第 38 条)**

税理士法第 38 条は、税理士に業務上知り得た秘密の保持義務を課しており、
違反は懲戒処分及び 2 年以下の拘禁刑又は 100 万円以下の罰金の対象となり
ます (税理士法第 60 条)。

**Cyrenza 守秘義務支援メカニズム:**

* **マルチテナント分離** (PostgreSQL 行レベルセキュリティ + Weaviate
  テナント別分離 + テナント別暗号化 at-rest + in-transit)
* **案件レベルの分離 (matter-level isolation)** — 同一テナント内において、
  クライアント別、エンゲージメント別の分離
* **サブプロセッサ (LLM プロバイダ) は契約上拘束されています** — 拡張
  された守秘義務条項を含むデータ処理契約 (DPA); テナントデータをモデル
  訓練に再利用することの明示的禁止
* **監査ログ** — クライアントデータへのアクセスをすべて改ざん不能に記録
* **情報障壁 (Chinese walls)** — 同一テナント内における監査チームと助言
  チームの間 — 監査・助言ハイブリッド型監査法人にとって重要

### 2.3 独立性 (公認会計士法 + JICPA 倫理規則)

法定監査を行う公認会計士は、公認会計士法第 24 条 (大会社等監査における
独立性要件) + JICPA 倫理規則 + 監査基準委員会報告書 + 上場企業について
は東京証券取引所のガバナンス要件に基づく独立性要件を負います:

* 一定の非監査業務の禁止
* 監査契約担当社員のローテーション (上場会社等監査人の場合)
* 大会社等監査における監査人ローテーション

Cyrenza は独立性を以下により支援します:

* **エンゲージメント分類** (法定監査 / 認められた非監査業務 / 禁止された
  非監査業務 / 範囲外) のエンゲージメントレベルでの設定
* **レビューエージェント** — 監査クライアントについて独立性紛争を引き起
  こす可能性のある記述をフラグ付け
* **情報障壁** — 同一テナント内における監査チームと助言チームの分離

---

## 3. クライアントエンゲージメント + スコープオブワーク・コンプライアンス

### 3.1 職業倫理規定に基づくエンゲージメント受任

必須受任時チェック項目:

* 能力 + 業務遂行能力
* 独立性 (特に法定監査)
* 利益相反スクリーニング (既存クライアント、相手方、家族・商業関係)
* AML リスク評価 (犯収法 — 第 6 章参照)
* 公共調達適格性 (中央省庁 + 地方自治体調達) — 公共セクター案件
* 金融機関重要アウトソーシング判定 (金融庁監督指針) — 金融機関向け案件

Cyrenza の提供:

* 弁護士法 + 弁護士職務基本規程 + JICPA 倫理規則 + 税理士倫理規定に整合
  したエンゲージメント受任ワークフロー
* テナント既存クライアントリストとの利益相反スクリーニングツール
* 弁護士法 + 公認会計士法 + 税理士法に整合したエンゲージメントレター
  テンプレート

### 3.2 エンゲージメントレター

必須記載事項:

* 業務範囲 (成果物、除外事項)
* 報酬基準 (固定額 / 時間制 / 成功報酬 — 弁護士の場合は弁護士報酬規程
  撤廃後の自由化を踏まえた合意; 公認会計士の場合は監査報酬決定基準)
* 賠償責任の制限 (弁護士法 + 弁護士職務基本規程上の制限; 公認会計士法 +
  JICPA 倫理規則上の制限; 非規制コンサルティング事業者については市場慣行
  上 12 ヶ月分報酬の上限が一般的、データ漏洩 + 重大な過失についてはカーブ
  アウト)
* 守秘義務 + IT セキュリティ条項
* AI 処理に関するサブプロセッサーフロースルー
* 解除、苦情処理 (単位弁護士会 / 税理士会 / JICPA) 及び紛争解決
* 金融機関重要アウトソーシングの場合は金融庁監督指針要求事項のフロー
  スルー

Cyrenza ツール `consulting-engagement-letter-builder` は弁護士法 +
公認会計士法 + 税理士法に整合したレターを生成し、標準的な賠償責任制限
及び AI 開示条項を含みます。

### 3.3 スコープドリフト管理

Cyrenza のメカニズム:

* エンゲージメント範囲を `engagement_metadata` スキーマで管理
* レビューエージェントが文書化された範囲を超えた出力をフラグ付け
* スコープ拡張についてはクライアント承認を必要とする変更指示書 (Change
  Order) ワークフロー

---

## 4. 守秘義務 + クライアントデータの取扱い

### 4.1 三層の守秘構造

1. **コモンロー守秘義務 + 弁護士 - 依頼者特権 (Bengoshi-Zen-kan-i)** —
   弁護士法第 23 条、刑法第 134 条、民訴 197 条 + 刑訴 105 条; 強力な保護
2. **職業倫理規定上の守秘義務** — JICPA 倫理規則第 114 条、税理士倫理規定、
   弁護士職務基本規程第 23 条
3. **法定データ保護** — 個人情報保護法 (APPI) — 個人情報について; 不正
   競争防止法第 2 条第 6 項 — 営業秘密について

### 4.2 営業秘密 (不正競争防止法第 2 条第 6 項)

不正競争防止法は「秘密として管理されている事業活動に有用な技術上又は
営業上の情報」を営業秘密として保護します。営業秘密として保護を受けるには
**秘密管理性、有用性、非公知性**の三要件が必要であり、AI プラットフォーム
上にクライアント営業秘密を保有する場合、技術的・組織的な合理的安全管理
措置が必要となります。

Cyrenza の合理的安全管理措置の証拠:

* 暗号化 at-rest (AES-256) + in-transit (TLS 1.3)
* DB 及びベクターストアレベルでのテナント分離
* 最小権限の RBAC + ABAC
* 全アクセスの監査ログ (フォレンジック追跡可能性)
* SOC 2 Type II + ISO 27001:2022 + ISO 27018:2019 外部認証

### 4.3 クライアントデータライフサイクル

* **取得** — Vault 経由 (アップロード、コネクタ同期、対話); 各データ
  ポイントを分類 (公開 / 内部 / 機密 / 高機密)
* **保管** — テナント境界内; 東京 (`ap-northeast-1`) を日本のデフォルト
  とする
* **処理** — DPA に基づきライセンスを受けた LLM プロバイダにより; モデル
  訓練に再利用しない
* **保管期間** — 案件別に設定可能; 公認会計士・監査関連記録は 7 年が
  デフォルト (会社法 + 商法上の帳簿書類保存期間に整合); 税理士関連記録
  は 7 年 (国税通則法 + 法人税法施行規則); 弁護士業務記録は 5–10 年
  (依頼者帰属物の取扱いに従う)
* **削除** — 期限到来時に自動削除; APPI に基づく削除請求があれば早期
  削除 (ただし APPI + 公認会計士法 + 税理士法上の保管義務を上回る場合に
  限る)

---

## 5. コンサルティング事業者向け AML

### 5.1 特定事業者ステータス (犯収法第 2 条)

犯収法第 2 条は以下のコンサルティングプロファイルを特定事業者に指定:

* **弁護士・弁護士法人** — 一定の取引 (宅地・建物の売買、現金等の管理、
  会社設立又は合併等の出資受領、信託の受託、本人特定事項の通知のみで
  取引の媒介を行う場合等) 第 2 条第 2 項第 47 号
* **公認会計士・監査法人** — 第 2 条第 2 項第 48 号
* **税理士・税理士法人** — 第 2 条第 2 項第 48 号
* **司法書士** — 第 2 条第 2 項第 47 号
* **行政書士** — 第 2 条第 2 項第 47 号 (一定の業務)
* **不動産業者** — 第 2 条第 2 項第 41 号

純粋な経営・戦略コンサルティングファームは上記特定取引を行わない限り
特定事業者には該当しませんが、引き続き贈収賄防止 (不正競争防止法 + 刑法)
の対象となります。

監督機関: 各単位弁護士会 (弁護士); JICPA (公認会計士); 各税理士会 +
日税連 (税理士); 各地方法務局 (司法書士・行政書士); 国土交通省 (不動産
業者); JAFIC (Japan Financial Intelligence Center) — 疑わしい取引の届出
受領機関。

### 5.2 特定事業者の義務

* 取引時確認 — 犯収法第 4 条
* 高リスク (PEP、高リスク第三国) について厳格な顧客管理 — 第 4 条第 2 項
* 取引時確認記録の作成・保存 — 第 6 条 (7 年間)
* 取引記録の作成・保存 — 第 7 条 (7 年間)
* 疑わしい取引の届出 — 第 8 条 (JAFIC へ届出)
* 内部管理態勢の整備 — 第 11 条

### 5.3 Cyrenza の貢献

* `consulting-client-onboarding` エージェント — PEP リスト確認、UN /
  外為法 / OFAC 制裁リストスクリーニング付き構造化 KYC ファイルを生成
* 監査証跡付きリスクタグ
* 疑わしい取引パターンを示唆する出力をレビューがフラグ — 最終的な届出
  判断は事務所のマネーロンダリング担当者 (MLRO) に帰属

---

## 6. 贈収賄防止 + 反汚職コンプライアンス

### 6.1 法令フレームワーク

* **刑法第 197 条–第 198 条** — 賄賂罪 (収賄罪・贈賄罪); 公務員に対する
  贈賄
* **刑法第 198 条 (贈賄)** — 罰則 3 年以下の拘禁刑又は 250 万円以下の罰金
* **不正競争防止法第 18 条** — 外国公務員等贈賄罪; 罰則 5 年以下の拘禁刑
  又は 500 万円以下の罰金 (第 21 条第 2 項第 7 号、両罰規定第 22 条 — 法人
  3 億円以下の罰金)
* **米国 FCPA** — 米国子会社・NYSE 上場のある日本企業向け
* **英国 Bribery Act 2010 (域外適用)** — 英国で事業の一部を行う日本企業
  向け
* **会社法第 960 条 + 第 967 条** — 会社役員等贈収賄罪 (商業賄賂)

### 6.2 コンサルティング特有のリスク

コンサルティング事業者は以下に特に晒されています:

* 公共セクター案件 — 中央省庁・地方自治体・独立行政法人・特殊法人
  関連の調達リスク
* 国際エンゲージメント — FCPA、UK Bribery Act、中国反不正当競争法等の
  ローカル反汚職法律
* 紹介料・コミッション・代理店報酬等
* 接待、贈答、出張、エンターテインメント

### 6.3 Cyrenza のサポート

* 不正競争防止法第 18 条 + JFTC ガイドライン + 経済産業省 外国公務員贈賄
  防止指針に整合したコンプライアンスプログラムテンプレート
* `consulting-anti-corruption-due-diligence` エージェント — 第三者
  スクリーニング
* レビューエージェント — 疑わしい支払いパターンを示唆する出力 (架空
  コミッション、簿外取引等) をフラグ
* エンゲージメント内のすべての推奨事項の監査証跡 — フォレンジック上の
  証拠能力

---

## 7. データ保護 (APPI + 個人情報保護委員会)

### 7.1 APPI における役割

* コンサルティング事業者は通常、クライアントの個人情報の取扱いについて
  **個人情報取扱事業者** (APPI 第 16 条第 2 項) として位置づけられます
* 個人データ取扱委託の場合は、コンサルティング事業者は委託先 (APPI 第 25
  条) として委託元の監督を受ける一方、AI プラットフォームに対しては自ら
  も委託元として監督義務を負います
* Cyrenza はサブ委託先又は委託先として位置づけられます

### 7.2 コンサルティング特有のリスク

* 要配慮個人情報 (APPI 第 2 条第 3 項 — 病歴、犯罪歴、被害事実等) の
  取扱い — 取得時の同意要件 (第 17 条第 2 項)
* マイナンバー — マイナンバー法上の特別取扱い
* 個人データの第三国移転 — APPI 第 28 条 (本人同意又は同等水準国・基準
  適合体制)
* 漏えい等報告 — APPI 第 26 条 (重大事案について個人情報保護委員会への
  報告及び本人通知が義務)

### 7.3 APPI 2024–2026 改正動向

個人情報保護委員会は以下の改正を検討中:

* AI 関連の特別ガイドライン
* 第三国移転規制の精緻化
* 報告・通知義務の対象拡大
* 民事制裁金 (集団訴訟) の検討

### 7.4 Cyrenza のメカニズム

* APPI 整合性のあるデータ取扱い委託契約 (DPA) を標準提供
* 第 28 条第三国移転コンプライアンス — SCCs 同等の契約措置 + 補完的
  技術措置 (米国 LLM プロバイダ向け)
* 高リスク処理向け PIA (個人情報保護影響評価) テンプレート
* デフォルトでの仮名化 + データ最小化
* 漏えい等報告ワークフロー (個人情報保護委員会 + 影響を受ける本人)

---

## 8. コンサルティング事業者向け AI ガバナンス

### 8.1 職業倫理上の側面

日本の職業倫理規定 (弁護士法、公認会計士法、税理士法) は AI 利用を明示
禁止していません。原則は変更されません:

* AI 出力に対する独立した職業的判断
* レビュー無しでの AI 結果の採用は不可
* AI 配備上の守秘義務 + データ保護
* 報酬透明性 — AI 駆動の効率化益を透明に取扱う

日弁連 弁護士業務における生成 AI 利用ガイドライン (2024 年) + JICPA
監査実務における AI 利用に関するガイドライン (2024 年) + 日税連 AI
利用に関するガイダンス (2024 年) はいずれも以下を強調:

* AI はツールであり、職業的判断の代替ではない
* 職業上の責任は受任した専門家に帰属
* クライアントへの AI 利用情報提供は推奨

### 8.2 AI 戦略 2024 + AI 事業者ガイドライン

内閣府 AI 戦略 2024 + METI + MIC + 個人情報保護委員会連合の AI 事業者
ガイドライン (2024 年改定) は AI 利用について 10 の原則を提示:

1. 人間中心
2. 教育・リテラシー
3. プライバシー確保
4. セキュリティ確保
5. 公正競争確保
6. 公平性、説明責任及び透明性
7. イノベーション
8. リスク管理
9. データの質
10. ガバナンス

### 8.3 EU AI Act 2024/1689 との自主的整合

日本は現在、ソフトロー アプローチを採用していますが、EU AI Act 同等の
規制が将来進化する見込みです。Cyrenza は AI Act の高リスク分類フレーム
ワークを自主的に適用し、EU 顧客との連携性を確保しています。

### 8.4 Cyrenza のサポート

* エンゲージメント別リスク分類
* 説明可能性層としてのレビューエージェント + プロベナンスマーカー
* AI 事業者ガイドライン整合テンプレート (日本版適合化済み)
* 重大事案ログ — `incident_log`

---

## 9. データ所在地 + ホスティング

### 9.1 提供リージョン

* **東京** — `ap-northeast-1` (日本テナントのデフォルト; 日本の主要
  金融機関 + 中央省庁クラウドワークロードと共配置)
* **大阪** — `ap-northeast-3` (オプション; 冗長化 + 災害復旧)
* **シンガポール** — `ap-southeast-1` (オプション)
* **東京 + 大阪フェイルオーバー** — 高可用性オプション

### 9.2 越境データ転送制限

デフォルトで日本国外への転送なし。オプション:

* **米国 FedRAMP 認定プロバイダ** — 特定ユースケースについて (テナント
  オプトイン付き)
* **テナントオプトイン (`cross_border_inference_consent`)** — 国際モデル
  プロバイダでの AI 推論
* APPI 第 28 条第三国移転コンプライアンス — SCCs 同等契約措置 + 補完的
  技術措置

### 9.3 公共セクター + 金融セクター固有要件

中央省庁・地方自治体・金融機関・特殊法人向け案件について:

* 東京ホスティング + リージョナル推論が標準
* 政府情報システムのためのセキュリティ評価制度 (ISMAP) リスト準拠を
  維持
* 金融庁監督指針重要アウトソーシング条項のフロースルー (audit access、
  サブプロセッサー同意、業務継続、データ分離)
* 中央省庁調達適格性のための政府調達協定 (GPA) 整合
* 第三国処理は明示的な発注者同意なしには実施しない

---

## 10. 認証 + 監査

* **SOC 2 Type II** — 年次監査; レポートは NDA に基づく
* **ISO 27001:2022** — 現行
* **ISO 27018:2019** — 現行 (クラウドにおける PII 保護)
* **ISO 42001:2023** (AI マネジメントシステム) — 2027 年目標
* **ISMAP (政府情報システムのためのセキュリティ評価制度)** — 2026 年
  目標 (中央省庁調達向け)
* **CSA STAR Level 2** — 2026 年目標
* **金融庁監督指針整合性宣言** — 現行

---

## 11. 契約上の規定

日本のコンサルティング事業者向けマスターサービスアグリーメント (MSA)
における規定:

1. **APPI 準拠データ取扱い委託契約** — 拡張守秘義務条項 (JICPA 倫理規則
   第 114 条、弁護士職務基本規程第 23 条、税理士倫理規定、金融庁監督指針
   をカバー)
2. **守秘義務** — コモンロー & 不正競争防止法上の営業秘密保護
3. **監査権** — 年次クライアント監査 + 合理的事由ある場合のアドホック監査
   + 単位弁護士会 / JICPA / 日税連 / 金融庁 / SESC からの監督要請に応じた
   フロースルー監査アクセス
4. **データ所在地** — 東京デフォルト; 契約上拘束力ある約束
5. **サブプロセッサ通知** — 新規 LLM プロバイダごとに事前通知; 異議申立
   権
6. **解除権** + **データポータビリティ** + **標準フォーマット (DOCX、
   XLSX、PDF、JSON、CSV) での引渡し**
7. **賠償責任の制限** — 弁護士案件は弁護士職務基本規程に整合; 公認会計士
   案件は JICPA 倫理規則に整合; 税理士案件は税理士倫理規定に整合; 非規制
   コンサルティング事業者については 12 ヶ月分報酬上限 (個人データ漏洩 +
   重大な過失についてはカーブアウト)
8. **保険** — 弁護士業務賠償責任保険 (弁護士法 + 単位弁護士会要件) +
   サイバー + データ漏洩保険
9. **可逆性** — 契約終了後 30 日以内のデータ削除
10. **金融庁監督指針上の必須条項** — 該当する場合 (audit access、
    サブプロセッサー同意、業務継続、データ分離、出口管理、規制機関への
    報告)

---

## 12. 外部弁護士向け検証チェックリスト

| # | 検証項目 | ステータス |
|---|---|---|
| 1 | 弁護士法第 72 条 + 第 77 条非弁護士業務禁止参照の正確性 (特に経営コンサルティングへの適用) | 検証要 |
| 2 | 公認会計士法第 47 条の 2 + 監査独占の整合性 (上場会社等監査人独立性も含む) | 検証要 |
| 3 | 税理士法第 52 条 + 税理士業務独占の取扱い | 検証要 |
| 4 | 弁護士 - 依頼者特権 (弁護士法第 23 条 + 刑法第 134 条 + 民訴 197 条 + 刑訴 105 条) の AI 支援コミュニケーションへの適用 | 検証要 |
| 5 | 国内専門家を有しない経営コンサルティングファームに対する業務独占の取扱い | 検証要 |
| 6 | 犯収法第 2 条特定事業者範囲 + 取引時確認記録 7 年保存期間 + 疑わしい取引届出基準の正確性 | 検証要 |
| 7 | 不正競争防止法第 18 条外国公務員等贈賄罪 + UK Bribery Act 域外適用 + JFTC エンフォースメント優先順位 | 検証要 |
| 8 | APPI における役割の明確性 (個人情報取扱事業者 vs 委託先 — エンゲージメント類型別) + 第 28 条第三国移転 | 検証要 |
| 9 | AI 戦略 2024 + AI 事業者ガイドライン + 日弁連 / JICPA / 日税連 AI ガイドライン整合性 | 検証要 |
| 10 | 不正競争防止法第 2 条第 6 項営業秘密三要件 (秘密管理性 + 有用性 + 非公知性) 整合性 | 検証要 |
| 11 | 公共調達要件 (政府調達協定 + ISMAP) — 中央省庁・地方自治体案件向け | 検証要 |
| 12 | 認証適合性 (ISMAP + CSA STAR Level 2 目標) | 検証要 |
| 13 | MSA 契約規定の妥当性 (賠償責任上限、職業賠償責任保険、金融庁監督指針フロースルー) | 検証要 |
| 14 | 多クライアント利益相反 + 監査・助言分離の情報障壁メカニズム | 検証要 |
| 15 | 越境データ転送保護 (特に日本-米国フロー、日本-中国 PIPL + DSL + CSL 整合性) | 検証要 |

---

## 13. 附属書

### 附属書 A — 用語集

* **JICPA** — 日本公認会計士協会 (Japanese Institute of Certified
  Public Accountants)
* **日税連** — 日本税理士会連合会 (Japan Federation of Certified Public
  Tax Accountants' Associations)
* **日弁連** — 日本弁護士連合会 (Japan Federation of Bar Associations)
* **APPI** — 個人情報の保護に関する法律 (Act on the Protection of
  Personal Information)
* **PPC** — 個人情報保護委員会 (Personal Information Protection
  Commission)
* **犯収法** — 犯罪による収益の移転防止に関する法律
* **JAFIC** — Japan Financial Intelligence Center
* **FSA** — 金融庁 (Financial Services Agency)
* **SESC** — 証券取引等監視委員会 (Securities and Exchange
  Surveillance Commission)
* **JFTC** — 公正取引委員会 (Japan Fair Trade Commission)
* **METI** — 経済産業省 (Ministry of Economy, Trade and Industry)
* **MIC** — 総務省 (Ministry of Internal Affairs and Communications)
* **ISMAP** — 政府情報システムのためのセキュリティ評価制度
* **外弁** — 外国法事務弁護士 (Gaiben — Foreign Law Solicitor)
* **MLRO** — マネーロンダリング担当者
* **PEP** — 政治的に重要な地位を有する者
* **PIA** — 個人情報保護影響評価
* **DPA** — データ取扱い委託契約

### 附属書 B — 連絡先

* **Cyrenza 個人情報保護管理者 (DPO)** — DPA で開示
* **Cyrenza セキュリティチーム** — MSA で開示
* **インシデントホットライン (24/7)** — DPA で開示

---

## 14. English Summary

This document is the Japanese Consulting compliance narrative for
Cyrenza, the AI platform serving Japanese consulting service
providers — strategy and management consultancies (MBB-style and
specialised boutiques); audit firms (kansa-houjin) regulated under
Kanrishi-hou (CPA Act); tax-accountancy firms (zeirishi-houjin)
regulated under Zeirishi-hou (Tax Accountant Act); law-firm
entities (bengoshi-houjin) regulated under Bengoshi-hou (Lawyers
Act); foreign-law solicitor firms operating under the Gaiben
framework (Foreign Lawyers Act 1986); SI / IT consultancies; and
public-sector consultancies engaged with central ministries and
local government.

**Frameworks addressed:**

1. **Professional licensing — strict UPL regime** — Bengoshi-hou
   Article 72 (UPL) is enforced more strictly in Japan than in
   most jurisdictions; non-lawyer consultants providing "law affairs
   for reward" risk criminal liability (up to 2 years imprisonment
   / JPY 3m fine). The Foreign Lawyer (Gaiben) framework allows
   registered foreign lawyers to practise foreign law within
   authorised scope. Cyrenza provides explicit guardrails for
   non-regulated management consultancies to stay outside Article
   72 reserves
2. **Audit + tax reserved scope** — Kanrishi-hou Article 47-2
   (audit-firm reserve); Zeirishi-hou Article 52 (tax-agent reserve);
   each with criminal penalties for unauthorised practice
3. **Confidentiality** — Penal Code Article 134 secrecy-disclosure
   crime applies to lawyers, doctors, pharmacists; Bengoshi-hou
   Article 23 + Bengoshi-Shokumu-Kihon-Kitei Article 23 lawyer
   confidentiality; CPA Act Article 27 + Tax Accountant Act
   Article 38; trade secrets under Unfair Competition Prevention
   Act Article 2(6)
4. **AML** — Han-Shu-hou (Crime Proceeds Transfer Prevention Act)
   designates lawyers, CPAs, tax accountants, judicial scriveners
   and others as specified businesses; 7-year retention; STR
   filing to JAFIC
5. **Anti-corruption** — Penal Code Articles 197–198 (bribery of
   public officials); Unfair Competition Prevention Act Article 18
   (foreign-public-official bribery — JPY 5m / 5 years individual,
   JPY 300m corporate); UK Bribery Act extraterritorial reach
6. **Data protection** — APPI + Personal Information Protection
   Commission supervision; Article 28 cross-border-transfer
   compliance; Article 26 mandatory breach reporting (since 2022)
7. **AI governance — soft-law approach** — Cabinet Office AI Strategy
   2024 + AI Business Operator Guidelines (METI + MIC + PPC, 2024
   revision) provide voluntary 10-principle framework; Japan
   maintains soft-law approach but Cyrenza voluntarily aligns with
   EU AI Act high-risk classification
8. **Outsourcing for financial-sector clients** — when consulting
   represents material outsourcing under FSA supervisory guidelines,
   audit-access, sub-processor consent, business-continuity, data-
   segregation provisions apply
9. **Public procurement** — GPA + Accounting Act eligibility for
   central-government mandates; ISMAP listing required for many
   government cloud workloads
10. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
    ISMAP target 2026 (critical for Japanese government mandates);
    ISO 42001:2023 AI management system target 2027

**Japan-specific notes:**

* Bengoshi-hou Article 72 is **strictly enforced** — Japanese
  consultancies must structure work to stay outside the lawyer
  reserve; Cyrenza guardrails flag outputs approaching reserved
  legal practice
* Penal Code Article 134 criminal-secrecy crime (Higi-Roji-Zai)
  applies to lawyers; LLM providers contractually bound (no formal
  Hilfsperson concept like Germany — but contract + APPI sub-processor
  framework provide functionally equivalent protection)
* Foreign-law solicitor (Gaiben) framework permits international
  consulting firms to practise foreign law within authorised scope;
  domestic Japanese law work remains reserved to Japanese lawyers
* APPI Article 28 cross-border-transfer regime tightened in 2022
  amendment; SCC-equivalent contractual measures + supplementary
  technical measures required for US LLM providers
* Tokyo (`ap-northeast-1`) is default region; ISMAP listing pathway
  for central-government mandates

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls)
  for conflict management — critical for audit / advisory split
  inside kansa-houjin
* Default hosting in `ap-northeast-1` (Tokyo); APPI-compliant
  cross-border framework for international LLM providers
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* APPI-compliant DPA with enhanced Article 134 confidentiality
  clauses
* Hosting commitment in chosen region; no transfer outside Japan
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights + audit access
  for Bar Association / JICPA / Japan Federation of Tax Accountants'
  Associations / FSA / SESC on regulator request
* Reversibility — 30 days post-termination
* Liability: capped at 12 months of fees; uncapped for breach of
  professional confidentiality + personal data breaches; CPA Act
  Article 27 / Tax Accountant Act Article 38 / Bengoshi-Shokumu-
  Kihon-Kitei Article 23 compliant for regulated mandates

**Status:** DRAFT — outside Japanese professional-services-law
counsel review pending. Verification checklist (15 items) provided
in section 12.

**Date:** May 2026
