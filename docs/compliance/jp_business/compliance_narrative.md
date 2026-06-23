# Cyrenza — 日本企業の事業運営コンプライアンス（オペレーション + 人事 + 財務会計 + 調達）

**ステータス:** 草案（顧客配布前に、会社法・労働法・個人情報保護法を専門とする日本の企業弁護士による精査が必要）
**作成日:** 2026年5月
**適用範囲:** 日本企業（株式会社、合同会社、合名会社、合資会社、特例有限会社、外国会社の日本支店、一般社団法人）におけるCyrenzaプラットフォームのコンプライアンス — 事業運営／オペレーション + 人事機能 + 財務会計 + 調達／購買
**対象読者:** 顧客企業の取締役／代表取締役／COO／CFO／人事部長／調達部長／コンプライアンス・オフィサー／個人情報保護責任者；AIソリューションを評価する社内法務；外部監査法人；CPAAOB監査人；労働組合・労働者代表

---

## 1. 要約

本文書は、事業運営、人事、財務会計、調達の各機能においてAIプラットフォームを利用する日本企業に適用される会社法、労働法、調達契約法、会計・税務、個人情報保護法上の要件に関するCyrenzaのコンプライアンス姿勢を記述するものである。

Cyrenzaは、業界別専門化（法律、金融、保険、商業不動産、住宅不動産、コンサルティング、マーケティング、**事業運営**）を備えた、187以上の専門エージェントを有する生成AIのSaaSプラットフォームを提供する。

**規制および専門的参照枠組み:**

1. **会社法（平成17年法律第86号）（Kaisha-hou）** — 株式会社の機関設計、取締役の職務、剰余金の配当、合併・分割・株式交換等の組織再編
2. **民法（明治29年法律第89号）（Minpou）** — 2017年改正・2020年4月施行による契約法の大改正；債権法分野の現代化
3. **労働基準法（昭和22年法律第49号）（Roudou-Kijun-hou）** — 労働条件の最低基準
4. **労働契約法（平成19年法律第128号）（Roudou-Keiyaku-hou）** — 解雇権濫用法理（第16条）；有期雇用無期転換ルール（第18条）
5. **労働組合法（昭和24年法律第174号）** — 労働組合の権利、不当労働行為禁止
6. **男女雇用機会均等法（昭和47年法律第113号）** — 性別・性的指向・性自認・婚姻・妊娠・出産による差別禁止
7. **障害者雇用促進法**＋ **障害者差別解消法**
8. **パワハラ防止法（労働施策総合推進法第30条の2）** — 2020年6月施行；2022年4月から中小企業適用
9. **個人情報保護法（平成15年法律第57号）（APPI）** — 2020年改正・2022年4月施行；越境移転規制（第28条）強化
10. **不正競争防止法** — 営業秘密保護
11. **犯罪収益移転防止法（Han-shu-hou）** — 特定事業者のマネーロンダリング対策
12. **下請法（下請代金支払遅延等防止法）** — 親事業者と下請事業者間の取引適正化
13. **独占禁止法（私的独占の禁止及び公正取引の確保に関する法律）** + **公正取引委員会**
14. **金融商品取引法（FIEA）（平成18年法律第65号）** — 上場企業の有価証券報告書、内部統制報告書（J-SOX）
15. **AI事業者ガイドライン（経済産業省・総務省 2024年）** + **AI戦略会議**

---

## 2. 会社法上の枠組み（Kaisha-hou）

### 2.1 法人格の種類

日本企業の主要な法人形態:

* **株式会社（Kabushiki-Kaisha; KK）** — 最も一般的；機関設計の柔軟性（取締役会設置／非設置、監査役設置／監査等委員会設置／指名委員会等設置の三類型）；最低資本金規制廃止（2006年）
* **合同会社（Goudou-Kaisha; GK）** — 米国LLC類似；社員の有限責任 + 内部自治の柔軟性；2006年導入後増加（外資系日本子会社で多用）
* **合名会社（Goumei-Kaisha）** — 全社員無限責任
* **合資会社（Goushi-Kaisha）** — 無限責任社員 + 有限責任社員
* **特例有限会社（Tokurei-Yuugen-Kaisha）** — 2006年以前の有限会社の暫定形態
* **外国会社の日本支店** — 会社法第817条以下（外国会社代表者の登録）
* **一般社団法人** — 一般社団・財団法人法（公益認定の場合は公益社団法人）

### 2.2 取締役の職務（会社法 第348条以下）

* **会社法第330条** — 株式会社と取締役の関係は委任関係；民法第644条の善管注意義務適用
* **会社法第355条** — 取締役の忠実義務
* **会社法第356条** — 競業取引・利益相反取引の制限
* **会社法第423条** — 取締役の損害賠償責任
* **経営判断の原則（Keiei-Handan-no-Gensoku）** — 大阪地裁・東京地裁判例で確立；情報・調査・判断過程の合理性
* **会社法第362条第4項** — 取締役会の必須決議事項（重要な財産の処分等）
* **会社法第362条第5項** — 内部統制システムの整備（大会社・委員会型）
* **金融商品取引法第24条の4の4** — J-SOX 内部統制報告制度（上場企業）

### 2.3 機関設計の三類型

会社法は上場企業に対し、3つの機関設計の選択肢を提供:

* **監査役会設置会社（Kansa-yaku-kai-setchi-kaisha）** — 伝統型；取締役会 + 監査役会（≥ 3名、過半数社外）
* **指名委員会等設置会社（Shimei-iinkai-tou-setchi-kaisha）** — 米国型；指名・監査・報酬の3委員会（過半数社外取締役）
* **監査等委員会設置会社（Kansa-tou-iinkai-setchi-kaisha）** — 2014年改正導入；中間型

CyrenzaのDE特化レビューアー層（`system-reviewer-business-finance_acct` + `system-reviewer-business-ops`）を用い、`business-board-meeting-prep`、`business-corporate-governance`、`business-strategic-planning`等のツールにより、取締役・委員会の文書化を支援。

### 2.4 株式持ち合い（mochiai-kabu）の考慮事項

日本独特の慣行として、関係会社・取引先間の戦略的な株式持ち合いがある。コーポレートガバナンス・コード（2018年改訂；2024年再改訂）原則1-4により、以下が要請される:

* **政策保有株式（cross-shareholdings）** — 個別銘柄ごとの目的・効果の検証
* **議決権行使方針** — 開示
* **減少傾向** — 機関投資家からの圧力により縮減

---

## 3. 労働法・人事コンプライアンス

### 3.1 労働基準法（Roudou-Kijun-hou）

* **第32条** — 法定労働時間（週40時間、1日8時間）
* **第36条** — 36協定（時間外労働の労使協定）；2019年4月施行・2020年4月中小企業施行の上限規制（月45時間 + 年360時間原則）
* **第37条** — 時間外・深夜・休日労働の割増賃金
* **第39条** — 年次有給休暇（最低10日付与；2019年4月以降は5日取得義務）
* **第89条** — 就業規則作成義務（常時10人以上労働者の事業場）
* **第106条** — 就業規則の周知義務

### 3.2 労働契約法（Roudou-Keiyaku-hou）

* **第3条** — 労働契約の合意原則
* **第7条** — 就業規則と労働契約の関係
* **第16条** — 解雇権濫用法理（解雇は客観的合理的理由 + 社会通念上相当でなければ無効）
* **第18条** — 有期労働契約の無期転換ルール（5年超で無期転換申込権発生）
* **第19条** — 雇止め法理（更新の合理的期待）
* **終身雇用の伝統** — 法的義務ではないが、第16条の解雇権濫用法理 + 整理解雇4要件（人員削減の必要性 + 解雇回避努力 + 人選の合理性 + 手続の妥当性）により事実上保障

### 3.3 男女雇用機会均等法 + ハラスメント防止

* **男女雇用機会均等法第5条** — 募集・採用における性差別禁止
* **第9条** — 妊娠・出産等に関する不利益取扱い禁止
* **第11条** — セクシュアル・ハラスメント防止措置義務
* **労働施策総合推進法第30条の2** — パワーハラスメント防止措置義務（2020年6月大企業；2022年4月中小企業）
* **育児・介護休業法** — 育児休業（最大2年）、介護休業

**HRツールにおけるAIバイアス:** Cyrenzaレビューアーは、人事アウトプットに均等法・労働施策推進法違反のおそれがないかチェック；人事担当者による手動確認が必須。

### 3.4 個人情報保護法（APPI）における雇用管理情報

* **APPI第18条** — 利用目的の通知・公表
* **APPI第27条** — 第三者提供の制限
* **APPI第28条** — 越境移転規制（2020年改正・2022年4月施行で強化）
* **「雇用管理情報」ガイドライン（個人情報保護委員会）** — 採用選考、人事評価、健康情報等の取扱い指針
* **マイナンバー法** — 社会保障・税番号の特別管理

**CyrenzaのHR運用:**
* マルチテナント分離 + RLS により他社のHRデータへのアクセスを防止
* `business-employee-onboarding`、`business-performance-review`、`business-compensation-analysis`エージェントは可能な限り仮名化・集計化されたデータで作業

### 3.5 事業承継・組織再編における労働契約承継

* **会社分割に伴う労働契約の承継等に関する法律（労働契約承継法 1999年）** — 会社分割時の労働者保護
* **5条協議** — 分割会社と労働者代表との事前協議義務
* **2条通知** — 個別労働者への書面通知（分割実行前）
* **異議申出権** — 不当な配置先指定の場合
* **事業譲渡** — 個別同意原則（民法第625条）

Cyrenzaの`business-ma-integration`エージェントは、JP特化の労働契約承継法5条協議書・2条通知書テンプレートを提供。

---

## 4. 調達・商事契約法

### 4.1 民法（Minpou）契約法 — 2017年改正

民法債権法分野の大改正（2017年5月成立、2020年4月施行）により、契約法が現代化:

* **民法第415条** — 債務不履行による損害賠償（要件の明確化）
* **民法第548条の2以下** — 定型約款（standard-form contract）規定の新設；組入要件・変更要件
* **民法第562条以下** — 契約不適合責任（旧 瑕疵担保責任）；履行追完請求・代金減額請求・損害賠償・解除
* **民法第565条** — 数量に関する契約不適合
* **民法第566条** — 通知義務（買主の検査・通知義務）
* **時効** — 一般債権10年（権利を行使することができる時から）／知った時から5年（短期）

### 4.2 商法・商事売買

* **商法第508条以下** — 商人間売買の特則（検査・通知義務、定期売買等）
* **商法第526条** — 商人間売買における買主の目的物検査・通知義務（旧型；契約不適合責任との関係注意）
* **国際物品売買契約に関する国際連合条約（CISG / ウィーン売買条約）** — 日本は2009年加入

### 4.3 下請法（Shitauke-hou）

下請代金支払遅延等防止法は、親事業者と下請事業者間の取引を規制:

* **第3条** — 下請代金の支払期日（受領後60日以内）
* **第4条** — 親事業者の禁止行為（下請代金減額、買いたたき、不当な経済上の利益提供要請等11類型）
* **公正取引委員会・中小企業庁** — 共管で執行
* **適用要件** — 資本金区分による（製造委託・修理委託・情報成果物作成委託・役務提供委託）

### 4.4 独占禁止法

* **私的独占の禁止及び公正取引の確保に関する法律** — 不公正な取引方法（一般指定 + 特殊指定）
* **公正取引委員会（Japan Fair Trade Commission, JFTC）** — 執行機関
* **企業結合審査** — 独禁法第10条以下；M&Aの届出基準

### 4.5 公共調達

* **会計法（昭和22年法律第35号）** — 国の契約の基本原則（一般競争入札原則）
* **予算決算及び会計令（昭和22年勅令第165号）** — 詳細手続
* **WTO政府調達協定（GPA）** — 日本は加盟国
* **e-Tender System** — 政府電子調達

### 4.6 外部委託先への調達分析業務委託

Cyrenzaを調達分析に利用する場合:
* **APPI第27条第5項各号** — 委託先の監督義務
* **APPI第28条** — 外国にある第三者への提供（越境移転）規制
* 委託契約上の監査権を顧客が留保

---

## 5. 会計・税務コンプライアンス

### 5.1 会社法・金融商品取引法（FIEA）開示枠組み

* **会社法第432条** — 計算書類の作成義務
* **会社法第435-444条** — 計算書類 + 事業報告（eigyou houkokusho） + 監査報告 + 附属明細書
* **金融商品取引法第24条** — 有価証券報告書（Yuukashouken Houkokusho、上場企業の年次報告書）
* **金融商品取引法第24条の4の7** — 四半期報告書（半期報告書 — Hannenki Houkokusho に2024年改正で変更）
* **金融商品取引法第24条の4の4** — 内部統制報告書（J-SOX）
* **企業内容等の開示に関する内閣府令** — 詳細様式
* **法人格別分類（KK / GK / LLP / 任意組合）** — 該当ルール特定

### 5.2 J-GAAP — 日本会計基準（ASBJ + JICPA）枠組み

* **大半の上場企業（約3500社）** がJ-GAAP適用；約250社が指定IFRS（指定国際会計基準）採用
* **企業会計基準委員会（ASBJ）** — 企業会計基準・適用指針発行
* **収益認識基準** — 企業会計基準第29号（IFRS 15-converged）；2021年4月以降開始事業年度から適用
* **金融商品会計基準** — 企業会計基準第10号（IFRS 9-related）
* **退職給付会計基準** — 企業会計基準第26号
* **税効果会計** — 企業会計基準第28号（IAS 12-aligned）
* **重要性の原則** — 日本会計実務における中核原則

### 5.3 J-SOX — 金融商品取引法第24条の4の4（内部統制報告制度）

* **対象** — 有価証券報告書提出会社（主に上場企業）の経営者
* **経営者評価** — 財務報告に係る内部統制（ICFR）の有効性評価
* **監査人意見** — 監査基準委員会報告書84
* **枠組み** — COSO 2013 または BAC基準（財務報告に係る内部統制の評価及び監査の基準 — 2023年改訂）
* **重要な勘定科目・アサーション** — 識別
* **設計・運用評価** — テスト
* **不備分類** — 統制不備、開示すべき重要な不備、重要な欠陥
* **個社別スコーピング** — 量的・質的重要性

### 5.4 監査基準委員会報告書（JSAS）

* **JSAS 240** — 不正リスク／**315** — リスク評価／**540** — 会計上の見積り／**700** — 監査報告書／**701** — 監査上の主要な検討事項（KAM、2021年3月期から）／**720** — その他の記載内容／**600** — グループ監査
* **企業会計審議会監査基準（BAC Auditing Standards）** — 金融庁設定
* **公認会計士法（CPA Act）** — 公認会計士の職業規制
* **公認会計士・監査審査会（CPAAOB、Kounin Kaikeishi Kansa Shinsa Kai）** — 金融庁の独立委員会；PIE監査人の独立監査監督
* **2017年監査改革（東芝事件後）** — 共同代表執行役任期 5+5年；ファーム・ローテーション検討；KAM必須
* **2023年監査改革** — PIE監査人監督強化 + 監査人責任調整

### 5.5 税務 — 日本の法人税体系

* **法人税（Houjin-zei）** — 国税；標準税率 23.2%
* **地方法人税** — 国税の付加；4.4%
* **法人住民税（Houjin Juuminzei）** — 都道府県・市町村税
* **法人事業税（Houjin Jigyouzei）** — 都道府県税；外形標準課税（資本金 > 1億円の大法人）
* **実効税率** — 約30%（地方税含む）
* **連結納税** — 2002年導入；2022年4月から「グループ通算制度（Group Tsuusan Seido）」に移行（法人税法第64条の9以下）
* **受取配当金益金不算入** — 法人税法第23条
* **外国税額控除** — 法人税法第69条
* **第二の柱（Pillar 2）GloBE 15% 国際最低税** — 2023年税制改正でIIR導入；2024年4月以降開始事業年度から適用；QDMTT + UTPRは2024年税制改正で提案

### 5.6 サステナビリティ開示 — SSBJ + ISSB 日本適用

* **サステナビリティ基準委員会（SSBJ）** — 2022年FASF（財務会計基準機構）下に設立
* **SSBJ基準** — ISSB IFRS S1/S2 準拠の日本基準；プライム市場上場企業向けFY27強制適用予定
* **任意開示** — それまでは任意
* **有価証券報告書のサステナビリティ情報セクション** — 2023年3月期から必須（プライム市場）
* **TCFD整合4本柱** — ガバナンス + 戦略 + リスク管理 + 指標と目標
* **温室効果ガス排出** — Scope 1 + 2 必須；Scope 3「重要な場合」

Cyrenzaの`business-esg-reporting`エージェントは、SSBJ整合報告書をサポートし、TCFD 4本柱 + プライム市場要件を反映。

---

## 6. SOX相当の内部統制

### 6.1 J-SOX — FIEA第24条の4の4 ICFR帰属枠組み

* **対象** — 有価証券報告書提出企業（上場企業）の経営者
* **内部統制報告書** — 提出義務
* **枠組み** — COSO 2013 または BAC財務報告に係る内部統制の評価及び監査の基準（2023年改訂）
* **重要な勘定科目 + アサーション** — 識別
* **設計 + 運用有効性テスト**
* **不備分類** — 統制不備 / 開示すべき重要な不備 / 重要な欠陥
* **対象会社スコーピング** — 量的 + 質的重要性
* **是正措置**

### 6.2 東京証券取引所コーポレートガバナンス・コード（2024年改訂）

* **TSE Corporate Governance Code（2024年6月改訂）** — comply-or-explain
* **基本原則1-5** — 株主の権利・平等性 / 株主以外のステークホルダー / 適切な情報開示と透明性 / 取締役会等の責務 / 株主との対話
* **基本原則4.2** — プライム市場：独立社外取締役 ≥ 1/3 ；2024年改訂で過半数推奨
* **コーポレートガバナンス報告書** — 開示必須
* **スチュワードシップ・コード（2020年改訂）** — 機関投資家向け

### 6.3 CPAAOB + JICPA + 金融庁監査人監督

* **CPAAOB独立監査監督** — PIE監査人
* **JICPA自主規制** — 非PIE監査人 + 品質管理レビュー
* **公認会計士法 + 公認会計士試験**
* **2017年監査改革** — パートナーローテーション強化 + ファームローテーション検討中 + KAM強制
* **2023年監査改革** — PIE監査人監督強化 + 監査人責任調整
* **金融庁公認会計士・監査法人監督指針（FSA Comprehensive Guidelines）**

Cyrenzaの`business-internal-controls`、`business-audit-preparation`エージェントは、JP特化の会社法 + FIEA + TSE + CPAAOB参照を含む。

---

## 7. 一般事業者向けマネーロンダリング対策（犯罪収益移転防止法）

### 7.1 犯罪収益移転防止法（Han-shu-hou）

特定事業者のマネーロンダリング対策:

* **第2条** — 特定事業者の指定（金融機関 + ファイナンスリース業 + クレジットカード業 + 宅地建物取引業 + 貴金属等取引業 + 郵便受取サービス業 + 電話受付代行業 + 司法書士 + 行政書士 + 公認会計士 + 税理士 + 弁護士等）
* **第4条** — 取引時確認義務
* **第6条** — 確認記録の作成・保存（7年間）
* **第7条** — 取引記録の作成・保存（7年間）
* **第8条** — 疑わしい取引の届出（**JAFIC** — Japan Financial Intelligence Center、警察庁刑事局組織犯罪対策部）
* **第11条以下** — 高リスク取引の厳格な顧客管理

### 7.2 関連法令

* **国際テロリスト財産凍結等法**
* **外国為替及び外国貿易法（外為法）** — 経済制裁の輸出入規制
* **金融庁ガイドライン** — 金融機関向けマネー・ローンダリング及びテロ資金供与対策に関するガイドライン

Cyrenzaツール:
* `business-kyc-onboarding`エージェントによるKYCファイル作成
* 制裁スクリーニング（外為法 + 国連 + OFAC米国関連）
* 保存期間: 関係終了後7年間（犯収法第6条・第7条）

---

## 8. 事業運営におけるAIガバナンス

### 8.1 日本のAIガバナンス枠組み

日本はソフトロー的アプローチを採用（EU AI法と対比）:

* **AI事業者ガイドライン（2024年4月）** — 経済産業省・総務省共同；事業者向け統合ガイドライン；10の指針
* **AI戦略会議** — 内閣府；ガバナンス検討
* **広島AIプロセス** — G7主導の生成AI国際規範
* **個人情報保護委員会（PPC）AI関連ガイダンス** — APPI下のAI利用指針

### 8.2 APPI + AI特化ガイダンス

* **APPI第18条** — 利用目的の通知（AI訓練データに適用）
* **APPI第27条** — 第三者提供制限（AI推論時のサードパーティ送信）
* **APPI第28条** — 越境移転規制（2022年4月施行強化）
* **PPC AI利用ガイダンス（2023年・2024年更新）** — 個人情報のAI利用指針

### 8.3 AI事業者ガイドラインの10の指針

1. 人間中心
2. 教育・リテラシー
3. プライバシー保護
4. 公平性
5. セキュリティ確保
6. 透明性
7. アカウンタビリティ
8. イノベーション
9. ガバナンス
10. その他

**Cyrenzaの位置付け:**
* CyrenzaはGPAI基盤モデル統合者 — 自身のハイリスク分類なし（EU AI法と対比）
* 日本のデプロイヤー（顧客企業）はAI事業者ガイドラインに従う
* CyrenzaはAI事業者ガイドライン整合の監査ログ + プライバシー影響評価テンプレートを提供

---

## 9. データレジデンシー + ホスティング

### 9.1 利用可能リージョン

* **東京** — `ap-northeast-1`（日本テナントのデフォルト）
* **大阪** — `ap-northeast-3`（冗長化オプション）
* **シンガポール** — `ap-southeast-1`（APAC冗長化オプション）
* 東京 + バックアップリージョン — 高可用性オプション

### 9.2 日本国外へのデータ移転

デフォルトでは日本国外へのデータ移転なし。テナントは`cross_border_inference_consent`パラメーターによるオプトイン形式で、国際モデルプロバイダーでのAI推論を選択可能。

* **APPI第28条** — 越境移転規制；同等水準国認定（EU、英国認定済）または「個人の権利利益を保護する上で必要な体制を整備している者」基準（同条第1項第2号）に基づく契約・技術的セーフガード

### 9.3 金融庁監督金融機関向け委託管理

Cyrenzaを金融庁監督金融機関のIT関連事業運営に利用する場合:

* **金融庁監督指針** — 「金融機関等におけるシステム上のリスク管理態勢の確保」
* **金融機関のサイバーセキュリティガイドライン（金融庁、2024年改訂）** — Cyber Security Strategy
* **FISC安全対策基準** — 金融情報システムセンター発行；金融機関のITセキュリティ事実上の標準

CyrenzaのDPAには、FISC安全対策基準・金融庁監督指針整合の委託管理条項を含む。

---

## 10. 認証・監査

* **SOC 2 Type II** — 年次監査；NDA下の報告
* **ISO 27001:2022** — 有効
* **ISO 27018:2019** — 有効（クラウドデータ保護）
* **ISMS（情報セキュリティマネジメントシステム）認証** — JIS Q 27001:2014 / ISO/IEC 27001:2013ベース；JIPDEC運営；**取得済み**
* **プライバシーマーク（PrivacyMark / Pマーク）** — JIS Q 15001:2017ベース；JIPDEC運営；2026年第3四半期取得目標
* **ISO 27701**（Privacy Information Management） — 2026年取得目標
* **FISC安全対策基準準拠評価** — 金融機関向け；計画中

---

## 11. 契約条項

日本企業顧客向けのMaster Service Agreement（MSA）に含まれる条項:

1. **APPI第27条第5項委託契約条項** — 委託先監督義務
2. **APPI第28条越境移転条項** — 同等水準国認定 / 体制整備基準
3. **金融庁監督指針整合委託管理条項** — 金融機関監督対象テナント向け
4. **FISC安全対策基準準拠条項** — 金融機関監督対象テナント向け
5. **下請法遵守協力条項** — 該当する場合
6. **監査権** — 年次 + 合理的事由がある場合のアドホック
7. **データローカライゼーション** — 東京（`ap-northeast-1`）；契約上拘束力
8. **解約権** + **データポータビリティ** + **引渡し**
9. **保険** — 専門業務責任 + サイバー + データ漏洩
10. **労働契約承継法協力条項** — M&A時

---

## 12. 外部弁護士検証チェックリスト

| # | チェック項目 | ステータス |
|---|---|---|
| 1 | 会社法（Kaisha-hou）参照の正確性 | 要検証 |
| 2 | 民法2017年改正（2020年施行）契約法整合性 | 要検証 |
| 3 | 労働基準法 + 労働契約法第16条解雇権濫用法理整合性 | 要検証 |
| 4 | 男女雇用機会均等法 + パワハラ防止法（労働施策総合推進法）AI HR出力遵守 | 要検証 |
| 5 | APPI 2020年改正（2022年4月施行）越境移転対応状況 | 要検証 |
| 6 | 労働契約承継法5条協議・2条通知の妥当性 | 要検証 |
| 7 | TSE Corporate Governance Code 2024年改訂対応 | 要検証 |
| 8 | J-SOX（FIEA第24条の4の4）内部統制報告制度遵守 | 要検証 |
| 9 | SSBJ + ISSB日本適用FY27プライム市場予定 | 要検証 |
| 10 | 第二の柱（Pillar 2）GloBE 2023年税制改正対応 | 要検証 |
| 11 | 犯罪収益移転防止法（Han-shu-hou）特定事業者該当性 | 要検証 |
| 12 | AI事業者ガイドライン10指針整合性 | 要検証 |
| 13 | 下請法遵守 — 親事業者・下請事業者の関係 | 要検証 |
| 14 | FISC安全対策基準遵守 — 金融機関監督対象テナント向け | 要検証 |
| 15 | データレジデンシー東京 + APPI第28条越境移転セーフガード | 要検証 |

---

## 13. 附属書

### 附属書A — 用語集

* **Kaisha-hou** — 会社法（平成17年法律第86号）
* **Minpou** — 民法（明治29年法律第89号；2017年改正・2020年施行）
* **Roudou-Kijun-hou** — 労働基準法
* **Roudou-Keiyaku-hou** — 労働契約法
* **APPI** — 個人情報保護法（Act on the Protection of Personal Information）
* **Han-shu-hou** — 犯罪収益移転防止法
* **FIEA** — 金融商品取引法（Financial Instruments and Exchange Act）
* **JAFIC** — Japan Financial Intelligence Center（警察庁）
* **CPAAOB** — 公認会計士・監査審査会（Certified Public Accountants and Auditing Oversight Board）
* **JICPA** — 日本公認会計士協会（Japanese Institute of Certified Public Accountants）
* **ASBJ** — 企業会計基準委員会（Accounting Standards Board of Japan）
* **SSBJ** — サステナビリティ基準委員会（Sustainability Standards Board of Japan）
* **PPC** — 個人情報保護委員会（Personal Information Protection Commission）
* **JFTC** — 公正取引委員会（Japan Fair Trade Commission）
* **FSA / 金融庁** — Financial Services Agency
* **TSE / JPX** — 東京証券取引所 / 日本取引所グループ
* **J-SOX** — FIEA第24条の4の4 内部統制報告制度
* **J-GAAP** — 日本会計基準
* **mochiai-kabu** — 株式持ち合い
* **JIPDEC** — 一般財団法人日本情報経済社会推進協会
* **FISC** — 金融情報システムセンター
* **DPA** — Data Processing Agreement / 委託契約

### 附属書B — 連絡先

* **Cyrenza個人情報保護責任者** — DPAに記載
* **Cyrenzaセキュリティチーム** — 基本契約書に記載
* **緊急対応手順（セキュリティ事象）** — DPAに記載の24/7ホットライン

---

## English Summary

This document is the Japanese Business Operations compliance narrative
for Cyrenza, the AI platform serving Japanese enterprises (KK, GK,
Goumei-Kaisha, Goushi-Kaisha, registered foreign-company branches,
ippan-shadan-houjin) across operations, HR, finance/accounting, and
procurement functions.

**Frameworks addressed:**

1. **Corporate law** — Companies Act (Kaisha-hou Law No. 86 of 2005);
   directors' duties under Articles 330 (mandate / duty of care) +
   355 (loyalty) + 356 (conflicts) + 423 (damages liability); business-
   judgment-rule (Keiei-Handan-no-Gensoku) judicially established;
   three governance models (kansa-yaku-kai-setchi-kaisha / shimei-
   iinkai-tou-setchi-kaisha / kansa-tou-iinkai-setchi-kaisha) per
   Articles 326-328; cross-shareholdings (mochiai-kabu) considerations
   under Corporate Governance Code Principles 1-4
2. **Civil contract law** — Civil Code (Minpou) 2017 reform effective
   April 2020 — modernised contract framework; Article 415+ damages;
   Article 548-2 ff. standard-form contract; Article 562-566 contract-
   non-conformity (replacing former defects-warranty); commercial-sale
   overlay under Commercial Code Articles 508-526
3. **Employment + HR law** — Labor Standards Act (Roudou-Kijun-hou)
   Articles 32 + 36 + 37 + 39; Labor Contracts Act (Roudou-Keiyaku-
   hou) Article 16 abuse-of-dismissal-right doctrine + Article 18
   five-year fixed-term-to-indefinite conversion; Equal Employment
   Opportunity Act anti-discrimination; Power Harassment Prevention
   Act (Labor Policy Act Article 30-2; large enterprises 2020, SMEs
   2022); APPI for employee data; lifetime-employment tradition
   shaped by integrated 4-element collective-dismissal test
4. **Procurement + commercial-contract law** — Subcontract Act
   (Shitauke-hou) for parent-contractor / subcontractor relations
   (60-day payment + 11 prohibitions); Civil Code 2017 reform;
   Commercial Code commercial-sale rules; Antimonopoly Act + JFTC;
   public procurement under Accounting Act + WTO GPA
5. **Accounting + tax** — J-GAAP (ASBJ Statements) for ~3500 listed
   companies; Designated IFRS option for ~250 companies; Companies
   Act Article 432 + 435-444 financial statements; FIEA Article 24
   Yuukashouken Houkokusho; Article 24-4-4 J-SOX Internal Control
   Report; Corporate Tax (Houjin-zei) standard rate 23.2% + local
   tax effective ~30%; Group Aggregation System (Group Tsuusan
   Seido) replacing consolidated tax filing 2022; Pillar 2 GloBE
   2023 Tax Reform IIR effective FY24+
6. **SOX-equivalent ICS** — J-SOX FIEA Article 24-4-4 + Implementation
   Rules; management Internal Control Report mandatory for listed
   Yuukashouken filers; auditor attestation per JSAS 84; framework
   COSO 2013 or BAC Standard (revised 2023); design + operating-
   effectiveness testing; deficiency classification (control deficiency
   / significant deficiency / material weakness); CPAAOB independent
   PIE audit oversight under FSA
7. **AML for general business** — Crime Prevention Money Laundering
   Act (Han-shu-hou) Article 2 designated-business list (FIs, real-
   estate, precious metals, lawyers, accountants, etc.); Article 4
   customer-identification; Article 6-7 record-retention 7 years;
   Article 8 suspicious-transaction reporting to JAFIC (Japan
   Financial Intelligence Center, NPA); Foreign Exchange and Foreign
   Trade Act (Gaitame-hou) sanctions
8. **AI governance** — AI Business Operator Guidelines (METI + MIC,
   April 2024) — 10 principles soft-law approach; PPC AI Guidance
   under APPI; Hiroshima AI Process G7-led generative-AI norms; APPI
   Article 28 cross-border-transfer restriction (strengthened 2022)
9. **Data residency** — Tokyo `ap-northeast-1` default; cross-border
   to non-equivalent jurisdictions blocked by default; opt-in via
   tenant parameter with APPI Article 28 safeguards
10. **Sustainability disclosure** — SSBJ (Sustainability Standards
    Board of Japan; established 2022 under FASF); SSBJ Japan
    Standards based on ISSB IFRS S1/S2 — effective FY27 mandatory
    for Prime Market listed companies (proposed); current
    Yuukashouken Houkokusho sustainability section + climate
    disclosure mandatory FY23+ for Prime Market

**Japan-specific notes:**

* Lifetime-employment tradition (shuushin-koyou) is not a statutory
  obligation but is functionally protected via Labor Contracts Act
  Article 16 abuse-of-dismissal-right doctrine + judicially developed
  4-element collective-dismissal test (necessity + avoidance effort +
  selection rationality + procedural fairness)
* Cross-shareholdings (mochiai-kabu) are a distinctive Japanese
  governance issue; institutional-investor pressure has driven a
  decade of unwinding; Corporate Governance Code requires
  individual-stock purpose + effect testing + voting-policy
  disclosure
* J-SOX (FIEA Article 24-4-4) is the closest analogue to US SOX
  Section 404 — management ICFR attestation for listed Yuukashouken
  Houkokusho filers; CPAAOB independent PIE audit oversight
* APPI Article 28 cross-border-transfer regime (2022 reform)
  recognises EU + UK as equivalent jurisdictions; transfers to
  other jurisdictions require contractual + technical safeguards
  meeting "equivalent protection standards"
* AI Business Operator Guidelines are voluntary (vs EU AI Act
  binding regime) — soft-law alignment with Hiroshima AI Process
  G7 framework; mandatory regime under consideration for high-risk
  use cases
* Tokyo default region (ap-northeast-1) for Japanese tenants
* PROV markers tie every factual statement back to source

**Contractual representations:**

* APPI Article 27(5) outsourcing-supervision clauses
* APPI Article 28 cross-border safeguards
* FSA + FISC safety-standards-conformant when client is FSA-
  supervised
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  data-protection obligations + intentional misconduct

**Status:** DRAFT — outside Japanese corporate / employment / data-
protection counsel review pending. Verification checklist (15 items)
provided in section 12.

**Date:** May 2026
