# Cyrenza — 日本の保険会社向けコンプライアンス

**ステータス:** ドラフト（保険業法・保険法・ソルベンシー・マージン
比率・経済価値ベースのソルベンシー比率（ESR）・個人情報保護法
（APPI）に精通する日本の保険法律専門家による顧客配布前のレビューが
必要）
**最終更新日:** 2026年5月
**範囲:** 金融庁（FSA）の監督下にある日本の保険会社向けの Cyrenza
プラットフォームのコンプライアンス — 損害保険会社（東京海上・
損保ジャパン・三井住友海上等）、生命保険会社（日本生命・第一生命・
住友生命等）、再保険会社、少額短期保険業者（ミニ保険）、保険ブローカー
+ 保険代理店、共済（協同組合保険）の一部
**対象読者:** 顧客企業の CISO / 個人情報保護管理者 / 取締役会 /
チーフリスクオフィサー / コンプライアンス部長; AI ソリューションを
評価する社内法務; 外部監査人; 金融庁検査官

---

## 1. エグゼクティブ・サマリー

本書は、金融庁（FSA）の健全性および行為規制監督の下で活動する日本の
保険会社に対する Cyrenza のコンプライアンス・ポジションを記述する
ものである。

Cyrenza は、8 つの業界（法務、金融、保険、商業用不動産、住宅用不動産、
コンサルティング、マーケティング、ビジネスオペレーション）にわたる
業界専門の SaaS 生成 AI プラットフォームであり、80 の業界エージェント
と 9 つのシステムレベルレビュアー（`system-reviewer-insurance` を
含む）を提供する。当該レビュアーは、テナントの管轄が `JP` に設定
された場合に自動的に有効化される **JP INSURANCE CHECKLIST** を保持
する。

**規制および専門参照フレームワーク:**

1. **保険業法（昭和 70 年法律第 105 号、平成 20 年（2008 年）大改正）**
   — 保険事業の許認可、監督、健全性規制、行為規制を所管する基本法
2. **保険法（平成 20 年法律第 56 号、2008 年制定）** — 保険契約に
   関する実体法（旧商法第 2 編第 10 章「保険」を継承し、現代化）
3. **金融庁保険監督局** — 保険業法に基づく監督権限の中心
4. **保険業法施行令・施行規則 + 金融庁告示** — 詳細実施規定
5. **金融庁「保険会社向けの総合的な監督指針」** — 監督上の期待事項
6. **日本ソルベンシー・マージン比率制度** — 現行の健全性指標
7. **経済価値ベースのソルベンシー比率（ESR）** — IFRS 17 + IAIS の
   ICS（Insurance Capital Standard）に整合する新制度。**2025/2026
   年度に本格導入** — 大規模改革
8. **個人情報の保護に関する法律（APPI、平成 15 年法律第 57 号、2020
   + 2021 年大改正）** — 日本の個人情報保護法; JP Legal コンプ
   ライアンスパック参照
9. **犯罪による収益の移転防止に関する法律（犯罪収益移転防止法）** —
   保険会社への AML 適用
10. **生命保険協会・日本損害保険協会** — 業界団体（標準約款・自主
    ガイドライン）
11. **生命保険文化センター・損害保険業務センター（そんぽADR センター）**
    — 業界 ADR 機関
12. **地震保険再保険特別会計（政府再保険）** — 地震保険の制度的特徴

---

## 2. 保険規制フレームワーク（FSA + ソルベンシー + 行為規制）

### 2.1 金融庁の保険監督

**金融庁（FSA）保険監督局** は、保険事業の許認可、健全性監督、行為
監督を所管する。日本の保険規制は **二層構造** である:

* **保険業法（保険業法・Hoken-Gyou-hou）** — 保険事業の運営、許認可、
  監督に関する規制（事業者規制）
* **保険法（保険法・Hoken-hou）** — 保険契約に関する実体法（契約
  規制）

金融庁は、以下の事項について監督する:

* 保険会社の許認可（生保・損保・再保険・少額短期保険業者）
* ソルベンシー・マージン比率 / 経済価値ベース ESR
* 内部統制・リスク管理体制
* 行為規制（保険募集・契約者保護・苦情処理）
* AML・反社会的勢力排除
* 大規模 IT・サイバー監督

### 2.2 ソルベンシー制度 — 現行 + ESR 移行

#### 現行: ソルベンシー・マージン比率

現行制度は **ソルベンシー・マージン比率** に基づき、**200% を業務
継続の目安** とする。算出方法は保険業法施行規則 + 告示で詳細に規定。

#### 移行: 経済価値ベースのソルベンシー比率（ESR）

**ESR（Economic Solvency Ratio）** は、**IFRS 17** と **IAIS の ICS
（Insurance Capital Standard）** に整合する新たな経済価値ベースの
健全性指標である:

* 99.5% の VaR（Value at Risk）を 1 年間の時点で測定
* IFRS 17 に整合した負債評価
* IAIS の ICS（保険資本基準）国際整合
* **2025/2026 年度に本格導入** — 段階的移行を経た最終ステップ

ESR は日本の保険健全性監督の根本的改革であり、内部モデル承認、
資本構成、再保険プログラムに重大な影響を与える。

### 2.3 Cyrenza の活用への影響

1. **金融庁「外部委託に関する監督上の取扱い」** — Cyrenza の利用は
   **重要な業務の外部委託** に該当する可能性がある。金融庁の期待:
   * 委託先選定基準・デューデリジェンス
   * 書面による外部委託契約 + 監査権
   * 金融庁の立入検査権限（保険業法第 129 条）
   * 二次外部委託の透明性
   * 重要な外部委託に係る届出
2. **金融庁「監督指針」(保険会社向けの総合的な監督指針)** — IT
   ガバナンス + サイバーセキュリティ + 業務継続管理
3. **守秘義務** — 保険業法第 100 条の 2（保険募集に関する禁止行為）
   + 民法上の守秘義務 + 個人情報保護法の安全管理措置
4. **業務継続管理（BCM）** — 金融庁監督指針の業務継続要件

### 2.4 金融庁の AI に対する期待

* **金融庁「AI 等を活用した革新的な金融サービスに関する基本的考え方」**
  — AI ガバナンスの基本姿勢
* **金融庁「保険分野における AI 活用に関する研究会報告書」** — 保険
  特有の AI 活用論点
* **生命保険協会・日本損害保険協会 AI ガイドライン** — 業界自主
  規制

Cyrenza の対応:

* **モデル・リスク管理** — プロベナンス・マーカー（PROV）+ レビュアー・
  エージェント + 信頼度指標 + 監査ログ
* **説明可能性** — すべての数値主張は引用マーカーに紐付く（保険業法上
  の説明義務、保険法第 6 条の重要事項説明と整合）
* **人間による監督** — エージェントの出力は意思決定支援のみ; 引受・
  料率・支払の最終決定は所属アクチュアリー / 引受担当 / 査定担当が
  行う

---

## 3. 保険法（2008 年制定）— 保険契約の実体法

### 3.1 保険法の制定

**保険法（平成 20 年法律第 56 号）** は、それまで商法第 2 編第 10
章「保険」に存在していた保険契約規定を独立法として現代化したもので、
**2010 年 4 月 1 日に施行** された。

主な改正点:

* **第 4 条 + 第 37 条 + 第 66 条 — 告知義務** — 質問応答型に転換
  （旧自発開示義務から、保険者の質問に対する応答義務へ）
* **第 28 条 + 第 31 条 + 第 55 条 + 第 59 条 + 第 84 条 — 解除
  原因・遡及効** — 整理
* **第 94 条 — 死亡保険契約の保険給付請求権の差押え禁止**
* **第 22 条 + 第 53 条 + 第 81 条 — 保険給付の履行期** — 「相当の
  期間」明確化
* **第 32 条 — いわゆる「ipso facto」条項** — 保険会社の破産時の
  保険契約者保護

### 3.2 第 20 条以降 — 給付請求・協力義務

**第 20 条以降の保険法** は、保険事故発生時の **通知義務 + 協力
義務** を定める:

* **第 14 条 + 第 50 条 + 第 79 条 — 通知義務**
* **第 21 条 + 第 52 条 + 第 81 条 — 損害発生通知**
* **第 22 条 + 第 53 条 + 第 84 条 — 保険給付請求**

Cyrenza のクレーム処理エージェントは、これらの条文の遵守を
レビューする。

### 3.3 Cyrenza 出力への影響

`system-reviewer-insurance` の JP チェックリストは:

* 保険法の関連条文を **条番号で引用** することを要求（民事系
  ジュリスプルーデンスの慣行）
* 旧商法の保険規定への言及は **2010 年 4 月以降は不適切** とフラグ
* 質問応答型告知義務（第 4 条 + 第 37 条 + 第 66 条）の正確な反映
* ipso facto 条項（第 32 条）の適切な適用

---

## 4. 行為規制 + クレーム処理

### 4.1 保険業法第 100 条の 2 + 募集規制

* **保険業法第 100 条の 2** — 保険募集に関する禁止行為（虚偽告知
  教唆 + 重要事項不告知 + 不当な乗換募集 等）
* **保険業法第 294 条 + 294 条の 2** — 保険募集人の説明義務 + 意向
  把握義務
* **金融庁監督指針** — 適合性原則 + 苦情処理態勢

### 4.2 業界 ADR — そんぽADR センター + 生命保険文化センター

* **そんぽADRセンター（一般社団法人日本損害保険協会）** — 損害保険
  分野の指定 ADR 機関
* **生命保険協会の生命保険相談・苦情対応窓口・指定 ADR 機関** —
  生命保険分野
* 金融庁による **指定 ADR 機関制度**（保険業法第 308 条の 2 + 第 308
  条の 3）
* 保険会社は ADR 機関の手続実施基本契約締結が原則

### 4.3 米国型 bad faith は存在しない

日本には米国型の bad faith 損害賠償制度は存在しない。クレーム遅延・
不適切処理に対する救済:

* 保険法第 22 条等の履行期違反 + 民法第 419 条の遅延損害金
* 民法第 415 条の債務不履行損害賠償
* 金融庁の行政処分（業務改善命令・業務停止命令・登録取消）
* 信義則（民法第 1 条第 2 項）に基づく損害賠償

---

## 5. AML — 日本の保険会社

### 5.1 適用範囲

**犯罪による収益の移転防止に関する法律（犯収法）** が適用される
保険関連業務:

* **生命保険** の特定の契約（保険料や受取人の確認）
* **損害保険** の特定取引（特定商品 + 高額取引）
* **少額短期保険業者** の特定取引

### 5.2 取引時確認 + 疑わしい取引届出

* 取引時確認（犯収法第 4 条 + 施行規則）
* リスクベース・アプローチ
* 高リスク先進諸国 / PEP の場合の追加的確認
* **疑わしい取引の届出** — 金融庁経由で **JAFIC（警察庁刑事局
  組織犯罪対策部犯罪収益移転防止管理官）** に届出

### 5.3 Cyrenza の貢献

Cyrenza は、構造化エージェントを通じて KYC + 制裁スクリーニング +
EDD ワークフローを支援する。疑わしい取引届出の意思決定は会社側の
責任である。

### 5.4 保管期間

犯収法第 7 条に基づく **7 年間** の取引時確認記録 + 取引記録の保管。

---

## 6. EU AI Act + 日本の AI ガバナンス

### 6.1 EU AI Act の域外適用

EU 居住者にサービスを提供する、または EU に拠点を有する日本の
保険会社にとって、EU AI Act 規則 (EU) 2024/1689 が域外適用される
可能性がある:

* **附属書 III §5(c)** — 生命保険・健康保険のリスク評価および料率
  算定 — **高リスク** に分類
* 第 25 条（第三国提供者の義務）

### 6.2 日本の AI ガバナンス

日本には現時点で包括的な統一 AI 法は存在しない。主要な枠組み:

* **政府「AI 事業者ガイドライン」（経産省 + 総務省 2024 年）** —
  事業者向け原則
* **「AI 戦略 2022」 + 内閣府 AI 戦略** — 政府の AI 政策方針
* **金融庁 AI 関連監督指針 + 業界ガイドライン**
* **個人情報保護委員会 AI 関連ガイドライン**

### 6.3 Cyrenza のポジション

* **Cyrenza は GP-AI インテグレーター（EU AI Act 第 25 条）** —
  固有の高リスク分類なし
* 生命保険・健康保険のリスク評価 + 料率算定に Cyrenza を **使用
  する事業者（deployer）** は高リスク義務を負う:
  * 基本的人権影響評価（FRIA、第 27 条 — EU AI Act 適用時）
  * 人間による監督（第 14 条）
  * ログ + 記録保管（第 12 条）
  * 重大インシデント報告（第 73 条）
  * アクチュアリーによる検証

---

## 7. データレジデンシー + ホスティング

### 7.1 日本の保険会社向け利用可能リージョン

* **東京** — `ap-northeast-1`（日本テナント標準; プライマリハブ）
* **大阪** — `ap-northeast-3`（DR / 代替）
* **シンガポール** — `ap-southeast-1`（代替; 顧客の国境越え同意必要）

### 7.2 国境越え移転

標準では、選択リージョンの外への移転なし。**APPI（個人情報保護法）
第 28 条の越境移転規制** が適用される:

* 同等水準国への移転 — 個人情報保護委員会指定（EU + 英国指定済）
* 同等水準措置を取る場合の越境移転（標準約款 + 委員会の補完的措置
  ガイドライン）
* 本人同意による越境移転

US モデルプロバイダ推論への移転は、テナント・オプトイン + プライバシー
影響評価が必要。

### 7.3 保険特有のデータ・カテゴリー

APPI には GDPR 第 9 条のような独立した「特別カテゴリー」階層は
存在しないが、**要配慮個人情報** の概念がある:

* **要配慮個人情報** — 病歴 + 健康診断結果 + 犯罪歴 等を含む
  （生保・健康保険・自動車保険の引受で重要）
* 取得時 **本人同意必須**（APPI 第 20 条第 2 項）

---

## 8. 認証 + 監査

* **SOC 2 Type II** — 年次の独立監査; レポートは NDA 下で開示
* **ISO/IEC 27001:2022** — 有効
* **ISO/IEC 27018:2019** — 有効（クラウド上の PII）
* **ISO/IEC 27017:2015** — クラウド・サービス・コントロール
* **ISO 22301:2019** — 事業継続管理
* **金融庁監督指針 IT ガバナンス整合** — 文書化された対応
* **FISC（金融情報システムセンター）安全対策基準** — 金融機関情報
  システム向けの日本固有のセキュリティ基準; 2026 年度内整合目標
* **PCI-DSS** — オンライン保険販売のカード処理範囲

---

## 9. 契約上の規定

日本の保険会社向け Master Service Agreement および DPA:

1. **外部委託契約** — 金融庁監督指針 + 保険業法第 129 条適合:
   * 金融庁立入検査権の反映
   * 二次外部委託通知（30 日）
   * 退出 + 移行支援
   * 重要な外部委託届出テンプレート
2. **金融庁監督指針 IT ガバナンス + FISC 安全対策基準整合**
3. **監査権** — 年次 + 合理的事由による特別監査; 金融庁検査権の
   反映
4. **データ・ローカライゼーション** — 標準は `ap-northeast-1`
   （東京）; 契約は選択リージョンに拘束
5. **APPI 第 28 条越境移転** — 同等水準措置の契約上の確保
6. **APPI 第 23 条委託先監督** — Cyrenza は受託者; 委託元の監督
   義務に対応
7. **解約 + ポータビリティ + 引継ぎ** — 30 日以内の返却 / 削除
8. **保険** — 専門職業賠償責任 + サイバー + 個人情報漏洩を市場
   水準でカバー
9. **責任限定** — 12 か月分の手数料を上限; 保険守秘義務違反 +
   個人情報漏洩 + 故意・重過失は上限なし
10. **準拠法 + 紛争解決** — 日本法準拠 + 東京地方裁判所または
    JCAA（日本商事仲裁協会）仲裁

---

## 10. 外部保険法律専門家向け検証チェックリスト

| # | 検証項目 | ステータス |
|---|---|---|
| 1 | 保険業法（平成 7 年法律第 105 号、2008 年大改正）の引用の正確性 | 要検証 |
| 2 | 保険法（平成 20 年法律第 56 号）の条番号の正確性 | 要検証 |
| 3 | 保険法 2010 年 4 月 1 日施行 — 旧商法保険規定の参照を排除 | 要検証 |
| 4 | 質問応答型告知義務（第 4 条 + 第 37 条 + 第 66 条）の反映 | 要検証 |
| 5 | 第 20 条以降の通知義務 + 第 32 条 ipso facto の適切な適用 | 要検証 |
| 6 | 現行ソルベンシー・マージン比率 → ESR 移行（2025/2026 年度）の正確性 | 要検証 |
| 7 | 金融庁監督指針 + IT ガバナンス整合性 | 要検証 |
| 8 | 外部委託契約の保険業法第 129 条 + 監督指針整合性 | 要検証 |
| 9 | 犯収法（AML）の保険業務適用範囲 + 7 年保管 | 要検証 |
| 10 | EU AI Act 域外適用の枠組み（生保・健康保険の高リスク分類） | 要検証 |
| 11 | 政府「AI 事業者ガイドライン」整合性 | 要検証 |
| 12 | APPI 第 28 条越境移転 + 第 23 条委託先監督の対応 | 要検証 |
| 13 | 要配慮個人情報の保険文脈での取扱い | 要検証 |
| 14 | そんぽADRセンター + 生命保険協会 ADR の参照 | 要検証 |
| 15 | 地震保険再保険特別会計 + 巨大災害（台風・地震）モデリング言及 | 要検証 |

---

## 11. 附属書

### 附属書 A — 用語集

* **金融庁（FSA）** — Financial Services Agency
* **保険業法** — Hoken-Gyou-hou（事業者規制）
* **保険法** — Hoken-hou（契約実体法、2008 年制定 / 2010 年施行）
* **ソルベンシー・マージン比率** — 現行健全性指標
* **ESR（経済価値ベースのソルベンシー比率）** — Economic Solvency
  Ratio（IFRS 17 + IAIS ICS 整合; 2025/2026 年度本格導入）
* **APPI** — 個人情報の保護に関する法律（Act on the Protection of
  Personal Information）
* **要配慮個人情報** — sensitive personal information（APPI）
* **犯収法** — 犯罪による収益の移転防止に関する法律
* **JAFIC** — 警察庁刑事局組織犯罪対策部犯罪収益移転防止管理官
  （日本の FIU）
* **FISC** — 金融情報システムセンター
* **そんぽADRセンター** — 一般社団法人日本損害保険協会指定 ADR
  機関
* **生命保険文化センター** — 生命保険業界の指定 ADR 機関
* **少額短期保険業者** — ミニ保険業者（保険業法第 2 条の 17）
* **共済** — 協同組合保険（一部金融庁監督外、所管省庁が異なる）
* **JCAA** — 日本商事仲裁協会

### 附属書 B — 日本の保険業界の特徴

* **巨大保険会社グループ** — 東京海上 + 損保ジャパン + 三井住友
  海上（損害保険）、日本生命 + 第一生命 + 住友生命（生命保険）
* **持ち合い株（mochiai-kabu）** — 保険会社間 + 保険会社 - 銀行 +
  保険会社 - 一般事業会社の持ち合い株式が M&A + 投資家関係に影響
* **地震保険再保険特別会計** — 政府再保険; 地震保険普通保険約款 +
  地震保険に関する法律 + 個別住宅への加入優遇
* **巨大災害（自然災害）リスク** — 台風（ハギビス 2019 + 最近の
  台風群）+ 地震 + 津波 + 洪水; キャットボンド市場 + 国際再保険と
  日本市場の統合
* **ESR 移行（2025/2026）** — IFRS 17 + IAIS ICS 整合の根本的改革

### 附属書 C — 連絡先

* **Cyrenza 個人情報保護管理者（DPO）** — DPA で開示
* **Cyrenza セキュリティチーム** — MSA で開示
* **インシデントホットライン** — DPA に 24/7 連絡先
* **保険ディリジェンス** — `insurance-diligence@cyrenza.com`
* **プライバシー** — `privacy@cyrenza.com`

---

## 12. English Summary

This document is the Japan Insurance compliance narrative for
Cyrenza, the AI platform serving Japanese insurance firms
supervised by the Financial Services Agency (FSA) — non-life
insurers (Tokio Marine, Sompo, MS&AD), life insurers (Nippon
Life, Dai-ichi Life, Sumitomo Life), reinsurers, small-amount
short-term insurers (mini-insurers), and intermediaries.

**Frameworks addressed:**

1. **Insurance contract law** — *Hoken-hou* (Insurance Act, Law
   No. 56 of 2008, in force 1 April 2010) — modernised
   substantive contract regime replacing prior Commercial Code
   provisions; Article 4 / 37 / 66 question-and-answer
   disclosure duty (replacing spontaneous disclosure); Article
   20+ notification + cooperation duties; Article 32 ipso facto
   provisions for insurer insolvency
2. **Insurance business regulation** — *Hoken-Gyou-hou*
   (Insurance Business Act, Law No. 105 of 1995 with major 2008
   reform) — licensing, supervision, conduct, outsourcing
3. **Solvency** — current Japan Solvency Margin Ratio framework
   transitioning to **Economic Solvency Ratio (ESR)** by
   **2025/2026** — IFRS 17 + IAIS Insurance Capital Standard
   (ICS) aligned; major reform
4. **Outsourcing** — FSA Supervisory Guidelines + Insurance
   Business Act Article 129 inspection rights apply to AI
   service providers; Cyrenza standard package supports
   notification + audit + sub-outsourcing transparency
5. **AML** — Act on Prevention of Transfer of Criminal Proceeds
   (*Hanzai Shueki Iten Boshi Hou*) applicable to life
   insurance + investment-linked + small-amount short-term
   insurance specific transactions; 7-year retention
6. **AI governance** — no comprehensive Japanese AI Act yet;
   government "AI Business Operator Guidelines" (METI + MIC,
   2024); EU AI Act Annex III §5(c) extraterritorially classifies
   life + health insurance pricing as HIGH RISK for Japanese
   insurers serving EU residents
7. **APPI (Privacy)** — sensitive-personal-information regime
   (*yo-hairyo kojin joho*) for health, criminal-record data;
   Article 23 outsourcer supervision + Article 28 cross-border
   transfer restrictions

**Japan-specific notes:**

* The 2008 Insurance Act + 2010 implementation fundamentally
  modernised Japanese insurance contract law; pre-2010
  Commercial Code references are no longer applicable
* Two-track regulation: *Hoken-Gyou-hou* (entity regulation) +
  *Hoken-hou* (contract regulation)
* Japan Solvency Margin Ratio at 200% is regulator's
  business-continuation benchmark; ESR transition by 2025/2026
  is most significant prudential reform in over a decade
* No US-style bad-faith damages framework; Article 22-equivalent
  payment-time provisions + Civil Code Article 415/419 delay
  damages + FSA administrative actions
* Industry ADR via *Sonpo Center* (P&C) and *Seiho Bunka Center*
  (Life) under the FSA-designated ADR scheme (Insurance Business
  Act Articles 308-2/308-3)
* Earthquake reinsurance via Government-backed Special Account
  is a distinctive Japanese feature; cat-bond market integrates
  Japan with global reinsurance
* Recent typhoon + nat-cat exposure (Hagibis 2019, recent
  typhoons) drives modeling considerations
* Cross-shareholding (*mochiai-kabu*) considerations affect
  insurance industry M&A and investor relations
* APPI 2020-2021 reforms strengthened cross-border transfer
  controls + sensitive-personal-information regime

**Posture:**

* Multi-tenancy with PostgreSQL row-level security + Weaviate
  per-tenant isolation + per-tenant encryption
* Default hosting in `ap-northeast-1` (Tokyo); region-locked
  by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Outsourcing agreement compliant with FSA Supervisory
  Guidelines + Insurance Business Act Article 129 inspection
  rights
* Hosting commitment in chosen region; no transfer outside
  Japan absent client opt-in + APPI Article 28 compliance
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* APPI Article 23 outsourcer-supervision support
* Annual client right-to-audit + ad-hoc audit rights for FSA
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach
  of insurance secrecy + personal data breaches + wilful
  misconduct
* Japanese law as governing law; Tokyo District Court or JCAA
  arbitration

**Status:** DRAFT — Japanese insurance-law counsel review
pending. Verification checklist (15 items) provided in Section
10.

**Date:** May 2026
