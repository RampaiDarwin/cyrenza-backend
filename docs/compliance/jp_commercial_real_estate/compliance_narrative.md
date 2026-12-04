> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — 日本商業用不動産関係者向けコンプライアンス・ナラティブ(投資家、アセットマネージャー、宅地建物取引業者、プロパティマネージャー、J-REIT)

**ステータス:** ドラフト(顧客配布前に、不動産法・税法・金融商品取引法・個人情報保護法を専門とする日本の弁護士による確認が必要)
**基準日:** 2026年5月
**適用範囲:** 日本の商業用不動産関係者向けCyrenzaプラットフォーム・コンプライアンス — 機関投資家(投資信託及び投資法人に関する法律(投信法)に基づくJ-REIT;不動産特定共同事業法(不特法)に基づくTMK・SPC構造);アセットマネージャー及びインベストメントマネージャー(金融商品取引法(金商法)に基づく投資運用業・投資助言代理業);宅地建物取引業者(宅建業法に基づく);プロパティマネージャー;不動産デベロッパー;長期保有投資家
**対象読者:** クライアント企業のCISO / 個人情報保護管理者 / 代表取締役 / コンプライアンス・オフィサー / マネー・ロンダリング報告責任者(MLRO);AIツールを評価する社内法務担当者;外部監査人;金融庁検査官(金商法登録業者向け);宅建業者の専任の宅地建物取引士

---

## 1. エグゼクティブ・サマリー

本書は、日本の商業用不動産関係者がAIプラットフォームを利用して投資メモランダム、アンダーライティング・モデル、賃貸借契約分析、デューディリジェンス報告書その他の業務成果物を作成する際に適用される規制、税務及び専門職としての義務に関するCyrenzaのコンプライアンス姿勢を記録するものです。

Cyrenzaは、業界別に専門化された生成AIのSaaSプラットフォームであり、商業用不動産分野は10の専門エージェント(CRE Acquisition、CRE Underwriting、CRE Asset Management、Investment Memorandum、Lease Abstraction、Tenant Credit Analysis、Property Valuation、Market Analysis、Capital Markets Advisory、Portfolio Strategy)によりカバーされ、専門レビュアーエージェント `cre-professional-output-review` の監督下にあります。

**規制及び専門職の参照枠組:**

1. **不動産登記法(平成16年法律第123号)** — 不動産登記制度の基本法;甲区(所有権)・乙区(所有権以外)区分
2. **民法第177条** — 不動産物権変動の対抗要件;登記による第三者対抗力
3. **借地借家法(平成3年法律第90号)(借借法)** — 借地・借家契約の特則;強行規定による借家人保護
4. **建物の区分所有等に関する法律(区分所有法)** — マンション・区分所有建物の枠組
5. **建築基準法(昭和25年法律第201号)** — 建築物の構造・防火・採光・建ぺい率(BCR)・容積率(FAR)
6. **都市計画法(昭和43年法律第100号)** — 12用途地域・市街化区域・市街化調整区域・地区計画
7. **不動産取得税法(地方税法第73条以下)** — 都道府県税;取得時課税3-4%
8. **登録免許税法(昭和42年法律第35号)** — 登記時の国税1.5-2%
9. **固定資産税(地方税法第341条以下)** — 市町村税;年間1.4%
10. **都市計画税(地方税法第702条以下)** — 市町村税;年間最大0.3%
11. **印紙税法(昭和42年法律第23号)** — 不動産売買契約書等の印紙税
12. **投信法(投資信託及び投資法人に関する法律)** — J-REIT規制枠組
13. **金商法(金融商品取引法)** — 投資運用業者・投資助言代理業者の登録
14. **不動産特定共同事業法(平成6年法律第77号)(不特法)** — TMK等の不動産特定共同事業
15. **犯罪収益移転防止法(犯収法)** — マネー・ロンダリング防止
16. **外国為替及び外国貿易法(外為法)** — 対内直接投資審査
17. **個人情報保護法(個情法)** — JP Legal Compliance Pack参照
18. **AI新法は未制定 — 各種ガイドラインによる対応** — JP Legal Compliance Pack参照

---

## 2. 不動産登記制度 + 民法第177条

### 2.1 二元的登記制度

日本の不動産登記制度は **不動産登記法(平成16年法律第123号)** に基づき、**法務局(法務省所管の地方支分部局)** が管轄します。

* **甲区** — 所有権に関する事項(所有者・所有権移転)
* **乙区** — 所有権以外の権利に関する事項(抵当権、根抵当権、地上権、賃借権等)
* **表題部** — 不動産の物理的概要(地番、地目、地積、家屋番号等)

### 2.2 登記の対抗要件性(民法第177条)

民法第177条は、不動産に関する物権の変動は、登記をしなければ第三者に対抗できないと規定しています。

**重要:** 日本の登記制度は、 **オーストラリアやシンガポールのトーレンス制度のような不可争性(indefeasibility)を有しません**。買主は前主の登記を信頼できますが、登記には公信力がないため、独立した権利の調査(売買契約の連鎖、占有関係、対抗要件具備時期)が依然として必要です。

* **登記の対抗力** — 登記は第三者対抗要件として機能
* **登記の公信力なし** — 登記された権利者が真実の権利者でない場合、買主は原則として保護されない
* **善意取得制度** — 動産には民法第192条の即時取得があるが、不動産には適用なし

### 2.3 タイトル・サーチ実務

* 登記事項証明書(全部事項証明書)— 法務局が交付する公文書
* オンライン登記情報サービス — 登記情報提供サービス(LIPS)経由でのオンライン取得が可能
* 公図 + 地積測量図 — 物理的範囲の確認
* 隣接地境界確認 — 境界確定協議書 + 境界石の現地確認

### 2.4 Cyrenzaのタイトル・デューディリジェンスへの貢献

Cyrenzaエージェントによる支援内容:
* 登記事項証明書の構造化解析 — 甲区・乙区・表題部の自動分類
* 抵当権・根抵当権の負担分析
* 賃借権登記の有無と対抗力評価
* 区分所有建物の専有部分・共用部分の登記分析
* 借地権付き建物のタイトル分析

**重要:** Cyrenzaは、司法書士または弁護士による登記調査・権利関係調査に代わるものではありません。日本の登記制度の特徴(公信力欠如)から、徹底した独立調査が必要です。

---

## 3. 不動産取得 + 移転メカニズム

### 3.1 多層的不動産取得税制

日本の不動産取得には **多層的な税負担** が伴い、合計で取得価格の5-7%程度となります(香港のSSD・シンガポールのABSDよりは低水準ですが、複数税目の重畳により複雑性が高い):

| 税目 | 課税主体 | 標準税率 | 課税ベース |
|---|---|---|---|
| 不動産取得税(地方税) | 都道府県 | 3% (住宅) / 4% (非住宅) | 固定資産評価額 |
| 登録免許税(国税) | 国 | 1.5-2% (所有権移転) / 0.4% (新築建物) | 固定資産評価額 |
| 印紙税(国税) | 国 | 段階的(取引額に応じ) | 売買契約書記載金額 |
| 消費税(国税) | 国 | 10% (建物部分のみ) | 建物代金 |

**重要なポイント:**
* 土地は消費税非課税(土地譲渡は非課税)
* 建物は消費税課税(課税事業者が売主の場合)
* 居住用住宅特例 — 一定要件で軽減税率
* 軽減税率の適用条件は逐次変動 — 取得時に最新法令確認必須

### 3.2 共有 vs SPC構造

* **直接保有** — 個人または法人が直接登記
* **TMK(特定目的会社)構造** — 不特法第2条第3項TMKを利用した倒産隔離構造;ABS・CMBS発行時に頻用
* **GK-TK構造** — 合同会社(GK) + 匿名組合(TK)を利用した節税構造;海外投資家からの邦内CRE投資の代表的ストラクチャー
* **REIT(投資法人)** — 投信法に基づく投資法人;J-REITとして上場

### 3.3 レビュアー必須チェック

CRE投資メモは以下を明示的に扱うこと:
* 不動産取得税 + 登録免許税 + 印紙税の合算負担の試算
* 消費税適用区分(土地建物按分)
* SPC構造の選択理由(倒産隔離・節税効果)

これらに沈黙する場合は **major issue** として扱われます。

---

## 4. 商業用賃貸借契約枠組(借地借家法)

### 4.1 借地借家法 — 強い借家人保護

日本の借地借家法(借借法)は **世界的にユニークなほど強い借家人保護** を提供しており、これは日本の商業用不動産バリュエーションに重大な影響を与えます。

### 4.2 普通借家契約 vs 定期借家契約

* **普通借家契約(借借法第28条以下)** — 原則として更新可能。賃貸人が更新拒絶するには、**正当の事由(せいとうのじゆう)** が必要(借借法第28条)。立退料の支払いを伴うことが通例。
* **定期借家契約(借借法第38条)** — 期間満了により確定的に終了する契約;書面による事前説明 + 書面契約が必須要件。1999年の法改正で導入され、商業用テナント向けには定期借家がデファクト・スタンダードに移行しつつある。

**バリュエーションへの影響:**
* 普通借家契約のテナントは、立退き困難 — 取引価格にディスカウント要因
* 定期借家契約のテナントは、契約期間満了で確実に退去 — 再開発フィージビリティ確保
* テナント・ファイナンシャル・コベナント:正当事由による立退き排除 = テナント側の長期占有保証

### 4.3 借家人指名権(立退料)

賃貸人による正当事由のない一方的な解約は、**立退料(たちのきりょう)** の支払を伴うのが通例:
* 立退料の算定 — 残存賃料相当額・移転費用・営業補償等
* オフィス賃貸では家賃の12-24か月分が一般的
* 商業施設・店舗では業態により大幅に変動(食物販、専門店等)

### 4.4 賃料改定

* **賃料改定条項** — 一般的な定期改定条項(2-3年ごとの市場賃料反映)
* **借借法第32条増減額請求権** — 公租公課の変動・経済事情の変動・近傍類似物件の賃料に照らして「不相当」な賃料については、当事者は減額・増額を請求可能 — **強行規定** であり、契約条項により完全排除不可
* **増額請求は強行規定の例外** — 契約による排除可能(賃借人保護のため、減額請求の排除は無効)

**レビュアー必須チェック:** 日本のCRE物件についてのリース・メモは、(i) 普通借家 vs 定期借家の区分 + (ii) 借借法第32条による賃料減額リスクを明示すること。これに沈黙する場合は **blocking issue**。

### 4.5 共益費 + 管理費

* 共益費・管理費は契約上の合意事項 — 借借法による直接規制なし
* オフィス・商業用賃貸では、共益費(共用部分の維持費)を別途請求するのが慣行
* CAMチャージ(米国概念)の概念は限定的 — 日本では包括的「共益費」が一般的

---

## 5. 税務枠組 — 保有・運用フェーズ

### 5.1 法人税

* **法人税(国税)** — 23.2%(中小企業軽減税率15%)
* **地方法人税(国税)** — 4.4%(2024年改正後)
* **法人住民税** — 都道府県・市町村;標準税率
* **法人事業税** — 都道府県;3.5-7.0%(資本金別)
* **実効法人税率** — 約30%(東京都)

### 5.2 固定資産税 + 都市計画税

* **固定資産税(市町村税)** — 1.4%(標準税率;市町村により異なる)
* **都市計画税(市町村税)** — 0.3%(都市計画区域内のみ)
* **課税標準** — 固定資産評価額(3年ごとに評価替え)
* **特例措置** — 住宅用地に対する課税標準特例(1/6・1/3軽減);商業用不動産には基本的に適用なし

### 5.3 J-REIT制度

* **法的根拠** — 投資信託及び投資法人に関する法律(投信法)
* **上場J-REIT** — 東京証券取引所J-REIT市場(2024年時点で60社以上;グローバルでも最大級のREIT市場)
* **税制** — 配当の90%以上を分配する場合、投資法人レベルで損金算入(実質的な無課税);投資主レベルで課税
* **資産配分要件** — 70%以上を不動産関連資産で構成;5%以下が現金等
* **倒産隔離** — 投資法人(REIT) + 資産運用会社(AMC)の二者間構造

**主要J-REIT:** 日本ビルファンド投資法人(NBF)、ジャパンリアルエステイト投資法人(JRE)、野村不動産マスターファンド投資法人、ユナイテッド・アーバン投資法人、グローバル・ワン不動産投資法人、星野リゾート・リート投資法人、産業ファンド投資法人、ジャパン・ホテル・リート投資法人、日本リテールファンド投資法人。

**レビュアー必須チェック:** J-REIT分析メモは、(i) 90%以上分配要件 + (ii) 70%以上資産要件 + (iii) スポンサーとの関係(関係者取引規制)を扱うこと。沈黙する場合は **major issue**。

### 5.4 不動産特定共同事業(TMK)

* **不特法第2条第3項TMK構造** — 倒産隔離 + パススルー課税
* 主としてCMBS・ABS発行、海外機関投資家による日本CRE投資のストラクチャー手段
* TMKは投資家からエクイティ + デット出資受領;不動産取得・運用・分配
* 監督官庁 — 国土交通大臣(主)/ 地方整備局

---

## 6. 都市計画 + 環境規制

### 6.1 都市計画法 — 12用途地域

都市計画法(昭和43年法律第100号)に基づき、**12の用途地域** が指定されます:

| # | 地域 | 主要用途 |
|---|---|---|
| 1 | 第一種低層住居専用地域 | 低層住宅 |
| 2 | 第二種低層住居専用地域 | 低層住宅 + 小規模店舗 |
| 3 | 第一種中高層住居専用地域 | 中高層住宅 |
| 4 | 第二種中高層住居専用地域 | 中高層住宅 + 中規模店舗 |
| 5 | 第一種住居地域 | 住居中心 + 大規模店舗・事務所制限 |
| 6 | 第二種住居地域 | 住居 + 大規模店舗 |
| 7 | 準住居地域 | 住居 + 道路沿線業務 |
| 8 | 田園住居地域 | 農業 + 住居(2018年新設) |
| 9 | 近隣商業地域 | 近隣商業 |
| 10 | 商業地域 | 商業 |
| 11 | 準工業地域 | 軽工業 + 商業 |
| 12 | 工業地域 / 工業専用地域 | 工業 |

各用途地域には **建ぺい率(BCR)** + **容積率(FAR)** が規定され、これは商業用不動産の開発フィージビリティの基本的決定要因となります。

### 6.2 建築基準法

* **建築基準法(昭和25年法律第201号)** — 建築物の構造・防火・採光・最低敷地面積
* **建築確認** — 建築主事による事前確認
* **完了検査 + 検査済証** — 完了時の確認
* **既存不適格建築物** — 法改正により従前は適合していた建築物が、改正後不適格となる場合;再建築時に新法準拠が必要

### 6.3 環境規制

* **環境影響評価法(環境アセス法)** — 大規模開発の環境アセス
* **土壌汚染対策法** — 土壌汚染区域の指定 + 浄化義務
* **エネルギーの使用の合理化等に関する法律(省エネ法)** — 大規模建築物のエネルギー基準
* **建築物のエネルギー消費性能の向上に関する法律(建築物省エネ法)** — 2017年施行;新築・増改築時の省エネ基準適合義務

### 6.4 Cyrenzaの貢献

各CRE投資メモが扱う事項:
* 用途地域 + BCR + FAR(残存使用権)
* 既存不適格の有無 + 再建築規制
* 土壌汚染リスク(過去用途分析)
* 省エネ基準適合義務

---

## 7. 対内直接投資審査(外為法)

### 7.1 外為法第27条 — 事前届出制度

**外国為替及び外国貿易法(外為法)** に基づき、外国投資家は日本の事業会社株式取得 + 不動産取得について **事前届出義務** を負う場合があります。

* **事前届出業種** — 武器・航空機・原子力・サイバー関連 + 上場会社株式の10%以上取得
* **CRE関連** — 純粋な不動産取得は基本的に届出義務外。但し:
  - 上場J-REITの10%以上取得 — 届出対象
  - 不動産関連事業会社の10%以上取得(CMS-licensed manager等) — 届出対象
  - 重要インフラ(データセンター、エネルギー関連、空港・港湾近接) — 届出対象

### 7.2 2020年改正後の厳格化

* **重要施設周辺地域・国境離島等の取引制限法(2021年6月施行)** — 重要施設(自衛隊基地、原子力施設等)周辺の不動産取得を事前届出対象化
* 注視区域・特別注視区域指定

### 7.3 Cyrenzaの貢献

* 外国投資家による日本CRE取得の外為法該当性フラグ
* 重要施設周辺の該当地域マップとの照合
* 届出書類のドラフト支援

---

## 8. 不動産業界のAML — 犯収法 + 宅建業法

### 8.1 特定事業者(犯収法第2条)

**犯罪による収益の移転防止に関する法律(犯収法)** に基づき、CRE関連特定事業者には以下が含まれます:

* **宅地建物取引業者** — 犯収法第2条第2項第43号(宅建業法に基づく免許者);売買仲介・代理を業として行う場合
* **司法書士** — 宅地建物の売買・贈与等の代理(犯収法第2条第2項第44号)
* **弁護士 + 税理士** — 特定の不動産取引代理(犯収法第2条第2項第44-45号)

### 8.2 取引時確認義務(犯収法第4条)

* **取引時確認** — 顧客 + 実質的支配者の本人確認
* **疑わしい取引の届出(犯収法第8条)** — 国家公安委員会・金融庁(JAFIC — Japan Financial Intelligence Center)
* **記録の保存(犯収法第6条・第7条)** — **7年間保存義務**(契約締結時から)

### 8.3 監督官庁

* **金融庁** — 金商法登録業者
* **国土交通大臣 / 都道府県知事** — 宅地建物取引業者
* **JAFIC(警察庁刑事局組織犯罪対策部内)** — 疑わしい取引届出の受理機関

### 8.4 Cyrenzaの貢献

* CDDドシエの構造化作成
* PEPスクリーニング + 制裁リスト照合(国連、OFAC、EU、外務省告示)
* 実質的支配者特定フロー
* リスク分類
* 完全な監査ログ
* 7年保存設定

**重要:** Cyrenzaは、MLROの「疑わしい」と判断する裁量に代わるものではありません。

---

## 9. AI規制 — PropTech + CRE AIツール

### 9.1 日本のAI規制枠組(現状)

日本にはEU AI Actのような包括的拘束的AI法は **存在しません**。主要な参照枠組:

* **AI事業者ガイドライン(統合版)(2024年経済産業省・総務省)** — 自主ガイドライン
* **広島AIプロセス国際指針(G7、2023)** — 国際的コミットメント
* **金融庁ガイドライン — 金融機関におけるAI活用** — 業種別ガイダンス
* **個人情報保護委員会 — AI・パーソナルデータ取扱い** — 個情法準拠
* **AI推進法(検討中)** — 2026年中に法制化議論進行中

### 9.2 Cyrenzaの位置付け

* AI事業者ガイドライン適合性を文書化
* 金融庁ガイドラインを金融業界向けテナント案件で参照
* PROV / WEB / FACT / CONSULTマーカーによる出所追跡 — 透明性要件サポート
* レビュアーエージェント — ヒューマン・オーバーサイト要件サポート

### 9.3 セクター別考察

* **AIバリュエーション・ツール(AVM)** — 不動産鑑定評価基準(国土交通省告示)に基づき、AVM出力は鑑定評価書を補完するもの;不動産鑑定士の独立判断に代替不可
* **AIテナント・スクリーニング** — 個情法・本人同意 + リスクベース公平性テスト

---

## 10. データ・レジデンシ + ホスティング

### 10.1 利用可能リージョン

* **東京** — `ap-northeast-1`(日本テナント向けデフォルト)
* **大阪** — `ap-northeast-3`(冗長性確保)
* **シンガポール** — `ap-southeast-1`(地域DR選択肢)

### 10.2 越境転送

個情法第28条(外国にある第三者への提供制限):
* **同等の保護水準にある国** — 韓国 + EU + EEA + 英国(2024年8月時点で告示指定);それ以外は本人同意必須
* **基準適合体制** — APEC CBPRまたは契約条項による補完

Cyrenzaのデフォルト — 域内(東京)ホスティング;越境はテナント `cross_border_inference_consent` オプトインによる。

### 10.3 金融庁監督指針

**金融商品取引業者等向け監督指針** — IT外部委託について:
* リスク評価 + 適切な業者選定
* SLA + 監査権
* 業務継続計画 + 出口戦略
* 主要システム委託は事前報告

Cyrenza DPAは金融庁監督指針準拠の標準条項を含みます。

---

## 11. 認証 + 監査

* **SOC 2 Type II** — 年次監査;NDA下で報告書利用可能
* **ISO 27001:2022** — 有効
* **ISO 27018:2019** — 有効
* **ISMAP(政府情報システムのためのセキュリティ評価制度)** — 評価中;2026年Q4取得目標
* **Pマーク(プライバシーマーク)** — 取得検討中
* **金融庁監督指針アライメント** — 金商法登録業者向けマンデート向けに完了

---

## 12. 契約条項

日本のCRE関係者向け業務委託基本契約(MSA)に含む主要条項:

1. **個人情報取扱委託契約条項** — 個情法第27条 + 第28条準拠
2. **AML協力義務** — Cyrenza作成KYCドシエに対する顧客アクセス権 + 監査権 + 7年保存
3. **金融庁監督指針準拠の外部委託契約条項** — 金商法登録業者向け
4. **データ・ローカライゼーション** — デフォルト東京;契約上拘束
5. **宅建業者協力義務** — CRE宅建業者向け案件(CDDドシエ監査支援、国交省検査支援)
6. **監査権** — 顧客による年次監査 + 合理的事由ある場合のad-hoc監査
7. **解約権** + **データ・ポータビリティ** + **引継ぎ**
8. **保険** — 専門職業人賠償責任保険 + サイバー + 個人情報漏洩

---

## 13. 外部弁護士向け検証チェックリスト

| # | 検証ポイント | ステータス |
|---|---|---|
| 1 | 不動産登記法(平成16年法律第123号) + 民法第177条登記対抗要件の正確性 | 要確認 |
| 2 | 登記の公信力欠如による独立調査必要性の正確性 | 要確認 |
| 3 | 不動産取得税 + 登録免許税 + 印紙税の合算負担計算 | 要確認 |
| 4 | TMK(不特法第2条第3項) + GK-TK構造の正確性 | 要確認 |
| 5 | 借地借家法 — 普通借家 vs 定期借家区分 + 正当事由要件 | 要確認 |
| 6 | 借借法第32条増減額請求権の強行規定性 | 要確認 |
| 7 | 用途地域(12種類) + BCR + FAR規制 | 要確認 |
| 8 | 既存不適格建築物 + 再建築規制 | 要確認 |
| 9 | 建築物省エネ法 適合義務 | 要確認 |
| 10 | J-REIT制度(投信法) — 90%分配 + 70%資産要件 | 要確認 |
| 11 | 外為法 — J-REIT 10%以上取得 + 重要施設周辺地域 | 要確認 |
| 12 | 犯収法第2条特定事業者範囲(宅建業者、司法書士、弁護士) | 要確認 |
| 13 | 7年記録保存(犯収法) 適切設定 | 要確認 |
| 14 | 金融庁監督指針準拠の外部委託契約条項 | 要確認 |
| 15 | 個情法第28条越境転送 + 告示指定国適用 | 要確認 |

---

## 14. 附属書

### 附属書A — 用語集

* **AML** — Anti-Money Laundering(マネー・ロンダリング防止)
* **AMC** — Asset Management Company(資産運用会社)
* **AVM** — Automated Valuation Model(自動評価モデル)
* **BCR** — Building Coverage Ratio(建ぺい率)
* **借借法** — 借地借家法
* **CRE** — Commercial Real Estate
* **CDD** — Customer Due Diligence(顧客デューディリジェンス)
* **DPO** — Data Protection Officer
* **FAR** — Floor Area Ratio(容積率)
* **FATF** — Financial Action Task Force
* **GK-TK** — 合同会社・匿名組合(構造)
* **個情法** — 個人情報の保護に関する法律
* **金商法** — 金融商品取引法
* **犯収法** — 犯罪による収益の移転防止に関する法律
* **JAFIC** — Japan Financial Intelligence Center
* **J-REIT** — 日本版上場不動産投資信託
* **MLRO** — Money Laundering Reporting Officer
* **PEP** — Politically Exposed Person(政治的公人)
* **PROV** — Provenance Marker(Cyrenza出所追跡)
* **SPC** — Special Purpose Company(特別目的会社)
* **宅建業法** — 宅地建物取引業法
* **TMK** — 特定目的会社(不特法第2条第3項)
* **不特法** — 不動産特定共同事業法

### 附属書B — 連絡先

* **Cyrenza個人情報保護管理者** — DPAに記載
* **Cyrenzaセキュリティチーム** — マスター契約に記載
* **緊急時連絡先(セキュリティ・インシデント)** — DPAに記載の24/7ホットライン

---

**ステータス:** ドラフト — 不動産法・税法・金融商品取引法・個人情報保護法を専門とする日本の弁護士による外部レビュー待ち。検証チェックリスト(15項目)第13章参照。

**日付:** 2026年5月

---

## 15. English Summary

This document is the Japanese Commercial Real Estate compliance
narrative for Cyrenza, the AI platform serving Japanese CRE actors —
institutional investors (J-REITs under the Investment Trust and
Investment Corporation Act (Toushi-Shintaku-hou); TMK and SPC
structures under the Real Estate Specified Joint Enterprise Act
(Fudosan-Tokutei-Kyoudou-Jigyou-hou)); asset and investment
managers (FIEA Type 1/4/9 registered firms); real estate brokers
(licensed under the Building Lots and Buildings Transaction
Business Act); property managers; developers.

**Frameworks addressed:**

1. **Property law + registration** — Real Estate Registration Act
   (Law No. 123 of 2004); Civil Code Article 177 — registration
   required for opposability against third parties; Japan does
   NOT have Torrens-style indefeasibility — the register has
   opposability force but no public-faith protection (no koushinryoku
   公信力)
2. **Lease framework — Land + Building Lease Act
   (Shakuchi-Shakuya-hou)** — uniquely strong tenant protection
   globally; ordinary leases (普通借家) automatically renewable
   absent "justifiable cause" (正当事由 seitou-jiyuu); fixed-term
   leases (定期借家) introduced 1999 are now de facto market
   standard for commercial; Article 32 statutory rent-reduction
   right is mandatory and cannot be contracted out
3. **Multi-layer tax** — Real Estate Acquisition Tax 3-4 % + Stamp
   Duty + Registration License Tax 1.5-2 % + 10 % Consumption
   Tax (building only; land exempt) on acquisition; annual Fixed
   Asset Tax 1.4 % + City Planning Tax 0.3 % on holding; total
   acquisition cost ~5-7 % of price (lower than HK / SG cooling
   measures but multi-layer)
4. **Zoning — City Planning Act 12 use zones + Building Standards
   Act** — building coverage ratio (BCR) + floor area ratio (FAR)
   are core development feasibility drivers; existing-non-conforming
   buildings (kison-futekikaku) face redevelopment constraints
5. **J-REIT regime** — Investment Trust and Investment Corporation
   Act; 60+ J-REITs listed on TSE J-REIT segment (among largest
   globally); 90 %+ distribution + 70 %+ real-estate assets
6. **TMK + GK-TK structures** — Fudosan-Tokutei-Kyoudou-Jigyou-hou
   TMK structures + GK-TK (Godo-Kaisha + Tokumei-Kumiai) are
   standard for cross-border investment into Japanese CRE
7. **FDI screening (FEFTA)** — pure real estate generally exempt;
   J-REIT 10 %+ acquisition triggers prior notification; 2021
   Important Facilities Surrounding Areas Act adds national-
   security-zone screening
8. **AML — Act on Prevention of Transfer of Criminal Proceeds
   (Hanzaitsuukin-Iten-Boushi-hou)** — real estate brokers,
   judicial scriveners, lawyers, tax accountants are obligated;
   7-year retention (longest among the 5 jurisdictions in this
   pack); JAFIC is FIU within National Police Agency
9. **AI governance** — no binding AI Act; AI Business Operator
   Guidelines (METI/MIC, 2024) + FSA financial-sector guidance +
   PPC AI/personal-data guidance — voluntary; AI Promotion Act
   under legislative consideration in 2026
10. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
    27018:2019; ISMAP target Q4 2026; FSA outsourcing-supervisory-
    guideline alignment for FIEA-registered tenants

**Japan-specific notes:**

* Tokyo (`ap-northeast-1`) is default region for Japanese tenants
* Cross-border to non-PPC-designated countries blocked by default
  (PPC has designated EU, EEA, UK, Korea as adequate)
* Japan does NOT have Torrens-style indefeasibility — every
  conveyancing matter requires independent title chain
  investigation
* Article 32 Land + Building Lease Act statutory rent-reduction
  right is the single most important valuation-uncertainty factor
  in Japanese CRE underwriting — even fixed-rent leases can have
  rent reduced by court order
* Fixed-term lease (定期借家) adoption is rising but legacy
  ordinary-lease portfolios face significant tenant-relocation
  cost (立退料 tachinokiryou typically 12-24 months' rent)
* CRE professional-output review service `cre-professional-output-review`
  enforces JP-specific blocking / major issues at synthesis time

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Tokyo hosting default; PPC-designated-country-only by default
* 7-year retention for AML / KYC artefacts (犯収法 obligated
  entities)
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* DPA aligned with Article 27 + 28 Personal Information Protection
  Act
* FSA Comprehensive Supervisory Guideline-aligned outsourcing
  clauses for FIEA-registered tenants
* Hosting commitment in Tokyo; no transfer outside PPC-designated
  countries without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for AML breach
  + personal data breaches

**Status:** DRAFT — pending review by Japanese counsel specialised
in real estate + tax + financial-services regulation + personal
data protection. Verification checklist (15 items) provided in
section 13.

**Date:** May 2026
