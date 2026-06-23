# Cyrenza — 日本住宅不動産事業者向けコンプライアンスパック(宅地建物取引業者・宅地建物取引士・不動産鑑定士・賃貸住宅管理業者)

**ステータス:** ドラフト(顧客への配布前に、宅地建物取引業法・賃貸借
法・不動産鑑定評価・マネー・ローンダリング対策に精通した日本の弁護士
による確認が必要)
**最終更新:** 2026年5月
**適用範囲:** Cyrenza プラットフォームの日本住宅不動産事業者向け
コンプライアンス — 宅地建物取引業法(昭和27年法律第176号)に基づく
免許を有する宅地建物取引業者(都道府県知事免許または国土交通大臣
免許)、宅地建物取引士、賃貸住宅管理業者(賃貸住宅管理業法に基づく
登録業者)、不動産鑑定士(不動産鑑定評価法に基づく登録)
**対象読者:** 顧客企業の代表取締役 / コンプライアンス責任者、個人
情報保護管理者、犯罪収益移転防止対策責任者、外部監査人、行政庁の
担当窓口

---

## 1. エグゼクティブ・サマリー

本書は、日本国内の住宅不動産事業者が AI プラットフォームを利用して
仲介業務、評価、物件広告、契約支援文書を作成する際に適用される規制
および職業倫理上の要件に関する Cyrenza のコンプライアンス姿勢を
記述するものである。

Cyrenza は業種特化型の生成 AI を提供する SaaS プラットフォームで
ある。住宅不動産部門は、評価(CMA / 住宅評価)、仲介、契約準備、
入居者審査(個人情報保護法上の枠組み内)、市場インテリジェンスの
ための専門エージェントを含む。

**規制および職業倫理の参照枠組み:**

1. **宅地建物取引業法(昭和27年法律第176号)** — 宅建業免許制度
   (都道府県知事免許 / 国土交通大臣免許);宅地建物取引士の資格
   要件;事務所ごとの専任宅地建物取引士配置義務(5名に1名以上)
2. **宅地建物取引業法施行令 + 宅地建物取引業法施行規則** — 重要
   事項説明書(35条書面)、契約成立後の書面交付(37条書面)、
   報酬の規制等
3. **REINS(Real Estate Information Network System / 指定流通
   機構)** — 専属専任媒介・専任媒介契約に係る登録義務(成立後
   5営業日以内 / 7営業日以内)
4. **不動産鑑定評価法(昭和38年法律第152号)** — 不動産鑑定士の
   登録制度;鑑定評価書の作成権限の専属性
5. **公益社団法人日本不動産鑑定士協会連合会(JAREA)鑑定評価
   基準** — 法令上拘束力ある国土交通省告示(平成26年5月1日)に
   基づく鑑定評価基準
6. **借地借家法(平成3年法律第90号)** — 借地・借家における
   借主保護;正当事由制度;定期借家・定期借地権の特則
7. **不動産登記法(平成16年法律第123号)+ 不動産登記令 + 不動
   産登記規則** — 登記制度;法務局
8. **宅地建物取引業法施行規則第15条の8** — 不動産広告の表示
   規制(不当景品類及び不当表示防止法 / 不動産の表示に関する
   公正競争規約と連動)
9. **不当景品類及び不当表示防止法(昭和37年法律第134号)** —
   消費者庁および都道府県の管轄
10. **登録免許税法(昭和42年法律第35号) + 不動産取得税(地方税
    法第7章) + 固定資産税 / 都市計画税(地方税法第8章)** —
    多層的な不動産取得・保有税制
11. **犯罪による収益の移転防止に関する法律(平成19年法律第22号 /
    犯収法)** — 宅建業者を特定事業者とし、本人確認・取引時確認・
    疑わしい取引の届出を義務付け
12. **賃貸住宅の管理業務等の適正化に関する法律(令和2年法律第
    60号 / 賃貸住宅管理業法)** — 賃貸住宅管理業者の登録制度
    (200戸以上の管理受託で登録義務)
13. **個人情報の保護に関する法律(平成15年法律第57号 / 個情
    法)** — 日本の個人情報保護法 (Japan Legal Compliance Pack
    参照)
14. **AI事業者ガイドライン(経済産業省 / 総務省、2024年)** —
    法的拘束力のないソフトロー;Japan Legal Compliance Pack 参照

---

## 2. 不動産仲介業者規制 — 宅地建物取引業法 + REINS

### 2.1 宅建業免許 — 宅地建物取引業法第3条

**宅地建物取引業を営むには免許が必要** であり、事務所の所在地によって
免許権者が異なる:

* **都道府県知事免許** — 1つの都道府県の区域内のみに事務所を設置
  する場合
* **国土交通大臣免許** — 複数の都道府県の区域内に事務所を設置する
  場合

**免許の有効期間:** 5年(更新可能)

**免許取得要件:**
* 宅地建物取引業法第5条の欠格事由に該当しないこと(過去の免許
  取消し、罰金刑等)
* **専任の宅地建物取引士を従業者5名に1名以上配置** すること
  (法第31条の3)
* **営業保証金(本店:1,000万円、支店:1事務所500万円)の供託**
  または **宅地建物取引業保証協会への加入**(法第25条 / 第64条
  の7)
* 宅建業者免許番号を全ての広告 + 名刺 + 事務所掲示板に明示
  (法第50条 / 第15条の8)

### 2.2 宅地建物取引士 — 宅地建物取引業法第15条以下

**宅地建物取引士(宅建士)** は、以下の業務を**独占的に**実施できる:

* **重要事項説明(35条書面)の説明** — 契約成立前
* **35条書面 + 37条書面 + 価格査定書類への記名押印**
* **重要事項説明書の交付**

宅地建物取引士の資格は宅地建物取引士資格試験合格 + 都道府県登録
(法第18条以下)による。

### 2.3 重要事項説明書(35条書面) — 法定義務

**法第35条**は、契約締結前に宅地建物取引業者が**重要事項説明
を実施**することを義務付けている。実施方法:

* **宅地建物取引士証の提示**
* **重要事項説明書の交付** および **読み上げ**
* **相手方の署名 / 押印**(従来は対面;2017年以降 IT 重説可)

#### 必要記載事項(法第35条第1項)

物件の表示、登記事項、法令上の制限(都市計画法、建築基準法、
河川法、文化財保護法等)、私道負担、飲用水・電気・ガス・排水
施設、未完成物件における完成時の形状、重要書類受領、契約解除、
損害賠償の予定額、手付金等の保全、支払金等の保全、ローン
特約、瑕疵担保責任、ハザードマップ参照(令和2年改正で追加)等

**違反:** 重大な違反は免許取消し事由(法第65条 / 第66条)。
契約の効力は基本的に維持されるが、損害賠償責任が生じうる。

### 2.4 報酬規制 — 宅地建物取引業法第46条

**宅地建物取引業者の受領できる報酬は告示で上限が定められている**
(国土交通大臣告示第1552号、最終改正令和元年):

#### 売買・交換における報酬(片手側ベース、消費税別)

| 取引価格(税抜) | 報酬上限(片手) |
|---|---|
| 200万円以下 | 5%(+消費税) |
| 200万円超 400万円以下 | 4% + 2万円(+消費税) |
| 400万円超 | 3% + 6万円(+消費税) |

* **800万円以下の低廉な空き家等の特例** — 18万円(+消費税)
  まで増額可能(平成30年告示改正)

#### 賃貸借における報酬

* **居住用** — 依頼者の承諾を得れば 1ヶ月分以内、双方合計で
  1ヶ月分が原則
* **居住用以外** — 双方合計で 1ヶ月分が上限

### 2.5 REINS(指定流通機構)登録義務

**REINS(Real Estate Information Network System)** は国土交通
大臣指定の不動産流通機構:

* **専属専任媒介契約** — 契約成立後 **5営業日以内** の登録義務
  (法第34条の2第5項)
* **専任媒介契約** — 契約成立後 **7営業日以内** の登録義務(法
  第34条の2第5項 + 施行規則)
* **登録証明書の交付** — 依頼者への交付義務
* **業務処理状況の報告** — 専属専任は1週間に1回以上、専任は2
  週間に1回以上

**4つの REINS:** 東日本REINS / 中部REINS / 近畿REINS / 西日本REINS

### 2.6 Cyrenza のサポート — 宅建業

* `residential-listing-agent` エージェントは、宅建業免許番号 +
  取引主任者氏名のプレースホルダーを含む広告マテリアルを生成
* `residential-buyer-agent` エージェントは、35条重要事項説明書
  ドラフトのレビューを支援(最終説明は宅建士が実施する旨を明示)
* 専門レビューエージェント `system-reviewer-residential-re`
  (JP-CHECKLIST)は次のものをブロッキング扱いとする:
  * 宅建業免許番号の記載がない広告
  * REINS 登録期日(5/7営業日)を超過した媒介契約ドラフト
  * 報酬上限を超える可能性のある報酬条項

---

## 3. 不動産取得・移転メカニクス

### 3.1 不動産登記制度

日本の不動産登記は **登記の対抗要件主義**(民法第177条) を採用:

* **法務局** — 全国の登記事務取扱機関(各地方法務局・出張所)
* **不動産登記簿** — 表題部 / 甲区(所有権) / 乙区(所有権以外
  の権利)
* **登記識別情報** — 平成17年改正以降の新登記識別情報(従来の
  権利証に相当)

**留意点:** 日本の登記は **公信力なし** — 登記された権利が真実で
なくても、登記を信頼した第三者が保護されるとは限らない(対抗要件
主義のみ)。これは英連邦の Torrens システム(公信力あり)との
重要な相違点。

### 3.2 売買契約 → 決済 → 登記の流れ

1. **重要事項説明** + **売買契約締結**(同時または直前)
2. **手付金** — 売買代金の 5-10% (慣行;民法第557条解約手付の
   推定)
3. **決済日**(契約から 1-2 ヶ月後が一般的) — 残代金支払 +
   登記申請 + 引渡し
4. **所有権移転登記** — 司法書士が法務局へ申請;同日に登記が
   反映されるのが通常

### 3.3 司法書士 — 登記専門職

* **司法書士法**(昭和25年法律第197号)に基づく登録職
* **登記申請の代理** は司法書士の独占業務(司法書士法第3条)
* 宅建業者は登記申請を代理できず、司法書士を介する必要がある

### 3.4 Cyrenza のサポート — 取引メカニクス

* `residential-property-due-diligence` エージェントは、登記
  事項証明書の処理 + 担保権分析を実施
* `document_extract` ツールは、登記事項証明書 PDF の処理に対応

---

## 4. 税制 — 多層的な不動産税制

日本の不動産税制は **多層的** であり、取得時 + 保有時に複数の税が
発生する:

### 4.1 取得時

#### 登録免許税 — 登録免許税法

* **所有権移転登記** — 課税標準(固定資産税評価額)× 税率
  * **土地** — 1.5%(本則2%; 軽減税率延長中)
  * **建物(住宅以外)** — 2%
  * **新築住宅(住宅用家屋)** — 0.15%(住宅用家屋証明書取得時)
  * **中古住宅(住宅用家屋)** — 0.3%(同上)
* **抵当権設定登記** — 債権金額 × 0.4%(住宅ローン軽減 0.1%)

#### 不動産取得税 — 地方税法

* **税率** — 取得価額(固定資産税評価額) × **3%(住宅 / 土
  地)** または **4%(住宅以外)**
* **軽減措置** — 自己居住用新築住宅 1,200万円控除等
* **納税** — 都道府県への納付(取得後3-6ヶ月以内に納税通知書
  送付)

#### 印紙税 — 印紙税法

* **不動産売買契約書** — 取引金額に応じた印紙(数千円〜数十万円)
* **不動産特例措置** — 軽減税率延長中(令和9年3月31日まで)

### 4.2 保有時

#### 固定資産税 — 地方税法第3章

* **税率** — 課税標準(固定資産税評価額)× **1.4%(標準)**
* **住宅用地特例**:
  * 小規模住宅用地(200㎡以下) — 課税標準 × 1/6
  * 一般住宅用地 — 課税標準 × 1/3
* **新築住宅軽減** — 一定要件下、3〜5年間 1/2 軽減
* **市町村税**(東京特別区は都税)

#### 都市計画税

* **税率** — 課税標準 × **0.3%(上限)** — 市町村条例で定める
* **市街化区域内のみ** に課税
* 固定資産税と同時に納付(市町村の合算納税通知書)

### 4.3 譲渡時

#### 譲渡所得税(国税)+ 住民税(地方税)

* **5年以下保有(短期譲渡)** — 譲渡所得 × **39.63%** (所得税
  30.63% + 住民税 9%)
* **5年超保有(長期譲渡)** — 譲渡所得 × **20.315%** (所得税
  15.315% + 住民税 5%)
* **居住用財産の3,000万円特別控除**(措置法第35条)
* **居住用財産の軽減税率** — 10年超保有 + 自己居住用 — 6,000万
  円以下部分 14.21%、6,000万円超部分 20.315%

### 4.4 Cyrenza のサポート — 税制

* `residential-property-valuation` エージェントは、評価レポート
  内に該当する登録免許税 + 不動産取得税 + 固定資産税 + 都市計画
  税の概算を表示
* レビューエージェントは、タックスシミュレーションの記載漏れ +
  特例適用の誤りをフラグ

---

## 5. 賃貸借法 — 借地借家法

### 5.1 借地借家法の構造

**借地借家法**(平成3年法律第90号)は、借地 + 借家を統合した法律で、
借主保護の伝統が強い:

* **第26条 法定更新** — 期間満了により当然更新(借主が異議なし
  の場合);更新後は期間の定めのない契約となる
* **第28条 正当事由** — 賃貸人は **正当事由** がなければ更新拒絶
  + 解約申入れができない;正当事由は判例上 ① 自己使用の必要性
  ② 過去の経過 ③ 利用状況 ④ 立退料 を総合考慮
* **第31条 対抗力** — 建物賃借人は引渡しを受けることで対抗力を
  取得(登記不要)

### 5.2 定期借家・定期借地

平成12年(2000年)導入の **更新のない契約** スキーム:

* **定期借家(借地借家法第38条)** — 公正証書 + 書面による契約
  + 定期借家であることの**事前説明書面交付** が要件;**期間満了
  により当然終了**(更新なし)
* **定期借地(借地借家法第22条以下)** — 50年以上 / 一般定期
  借地権・建物譲渡特約付借地権・事業用定期借地権の 3 類型

### 5.3 賃料増減請求 — 借地借家法第32条

* **賃料増減請求権** — 経済事情変動 + 近傍同種借家の賃料との
  比較等により増額・減額請求できる(法第32条第1項)
* **不増額特約** — 一定期間不増額の特約は有効(法第32条第1項
  ただし書)
* **不減額特約** — 一般的な賃貸借では特約により**減額請求権を
  排除できない**(借主に不利な特約は無効、法第32条第3項);ただし
  定期借家には例外あり

### 5.4 賃貸住宅管理業法 — 令和2年法律第60号

**賃貸住宅管理業法**(2020年制定、2021年6月15日全面施行)は、
不動産管理業に対する初の登録制を導入:

* **登録義務** — 200戸以上の管理受託事業者
* **業務管理者** の事務所ごとの配置義務
* **重要事項説明** — 管理受託契約の締結前
* **特定転貸事業者(サブリース業者)** に対する不当勧誘禁止 +
  誇大広告禁止 + 重要事項説明義務

### 5.5 Cyrenza のサポート — 賃貸借

* `residential-leasing-agent` エージェントは、借地借家法に
  整合する賃貸借契約ドラフトを生成
* レビューエージェントは次のものをブロッキング扱いとする:
  * 不減額特約のある一般借家(法第32条違反のおそれ)
  * 定期借家における事前説明書面の不備
  * 200戸以上の管理受託で賃貸住宅管理業登録のない事業者の
    管理委託契約

---

## 6. エネルギー効率 + 持続可能性

### 6.1 建築物省エネ法 — 改正と義務化の進展

**建築物のエネルギー消費性能の向上に関する法律**(平成27年法律
第53号 / 建築物省エネ法)は段階的に強化:

* **大規模建築物**(2,000㎡以上)— 適合義務 + 省エネ性能向上
  計画認定
* **中規模建築物**(300㎡以上 2,000㎡未満)— 届出義務
* **小規模住宅**(300㎡未満)— 説明義務(令和3年4月)

**令和7年(2025年)4月** より、**全ての新築住宅 + 非住宅** に
省エネ基準への適合義務が拡大(BELS適合義務化と並行)。

### 6.2 BELS — 建築物省エネルギー性能表示制度

**BELS(Building-Housing Energy-efficiency Labeling System)**:
* 第三者機関(評価機関)が省エネ性能を **★1 〜 ★5** で評価
* **新築 + 既存** ともに評価可能
* 不動産広告における BELS 結果の記載は**任意**(令和4年4月以降は
  推奨)

### 6.3 ZEH(Net Zero Energy House)

* **ZEH ロードマップ**(経済産業省) — 2030 年までに新築住宅の
  平均で ZEH 実現を目標
* **ZEH 補助金** — 経産省・国交省・環境省 共同事業

### 6.4 Cyrenza のサポート — 持続可能性

* `residential-listing-agent` エージェントは、BELS 評価および
  ZEH 適合状況を物件情報に反映
* レビューエージェントは、エネルギー性能の根拠なき "省エネ" 主張
  をフラグ

---

## 7. 不動産仲介業者の AML — 犯罪収益移転防止法

### 7.1 特定事業者としての宅建業者 — 犯収法第2条

**犯罪による収益の移転防止に関する法律(犯収法)** 第2条 は、宅
地建物取引業者を **特定事業者** として指定している:

* **取引時確認** — 宅地建物の売買契約・代理契約・媒介契約締結時
  + 200万円超の現金等の受領時(法第4条)
* **本人特定事項の確認** — 氏名 + 住居 + 生年月日(個人) + 法人名
  + 本店所在地(法人)
* **取引目的・職業 / 事業内容の確認**
* **実質的支配者の確認** — 議決権の25%超を直接・間接に有する
  個人を特定

### 7.2 高リスク取引 — 厳格な確認

**法第4条第2項** の高リスク取引(なりすまし疑いがある取引、外国
PEPs、特定国・地域の居住者等):
* 通常確認に**追加した本人確認措置**
* 200万円超の取引について、資金の出所等の確認

### 7.3 疑わしい取引の届出 — 法第8条

* **JAFIC(Japan Financial Intelligence Center / 警察庁)** へ
  オンライン届出
* 国外送金 + 多額現金 + 短期間反復 + 仮装取引 + 名義借り等が
  典型的な届出事象

### 7.4 取引記録 + 確認記録 — 法第7条 / 第6条

* **取引記録** — 取引日から **7年間** 保存
* **確認記録** — 取引終了から **7年間** 保存

### 7.5 監督官庁

* 宅建業者の犯収法監督は **国土交通省 / 都道府県知事** が実施
* JAFIC は届出受理 + 分析 + 捜査機関との連携

### 7.6 制裁・テロ資金供与防止

* **国際テロリスト財産凍結法**(平成26年) + **外国為替及び外国
  貿易法**(外為法) — 制裁対象者リスト
* 経済産業省 / 財務省 公表のリスト + 国連制裁リスト
* OFAC は法的拘束力なし(海外取引時参照)

### 7.7 Cyrenza のサポート — AML

* **取引時確認** — `residential-buyer-onboarding` および
  `residential-seller-onboarding` エージェントが取引時確認
  記録を構造化
* **実質的支配者** — 法人購入者の議決権構造マッピング
* **PEP スクリーニング** — PEP データベースとの統合
* **リスク分類** — 通常 / 高リスク
* **記録保存** — 7年自動保存(犯収法準拠);早期削除のロック
* **制裁スクリーニング** — 国連 + 国際テロリスト財産凍結法 +
  OFAC(クロスボーダー時)

**重要:** Cyrenza は犯収法統括管理者の判断を代替するものでは
ない。疑わしい取引の届出は事業者の判断による。

---

## 8. 消費者保護 — 不動産特有

### 8.1 不当景品類及び不当表示防止法 + 公正競争規約

**不当景品類及び不当表示防止法(景品表示法)** + **不動産の
表示に関する公正競争規約**(全国不動産公正取引協議会連合会):

* **おとり広告 / 二重価格表示の禁止**
* **必要表示事項** — 物件種別、所在地、交通、面積、駅徒歩
  分数(80m=1分換算)、建築年月、価格、引渡し時期、取引態様等
* **特定用語の使用禁止 / 制限** — "完全" "絶対" "最高" 等の
  使用制限;新築は完成後 1 年未満かつ未居住に限る等
* **ペナルティ** — 措置命令 + 課徴金(売上の 3%) + 公正競争
  規約違反は協議会による警告 + 違約金

### 8.2 消費者契約法

* **消費者契約法第8条 / 第8条の2** — 損害賠償責任全部免除条項
  の無効
* **消費者契約法第9条 / 第10条** — 平均的損害額を超える違約金
  条項の無効、消費者の利益を一方的に害する条項の無効

### 8.3 民法瑕疵担保責任 — 契約不適合責任

* **民法改正(2020年4月施行)** により、瑕疵担保責任から **契約
  不適合責任** に再構成(民法第562条以下)
* **追完請求 + 代金減額 + 損害賠償 + 契約解除** が買主の救済手段
* 居住用不動産の売主が事業者の場合、責任期間を契約で短縮できる
  範囲が制限

### 8.4 Cyrenza のサポート — 消費者保護

* `residential-listing-agent` エージェントは、景品表示法 +
  不動産公正競争規約への適合を確認
* レビューエージェントは次のものをブロッキング扱いとする:
  * 必要表示事項を欠く広告
  * 過大な表示語(完全 / 絶対 / 最高 / 完璧 等)
  * 「新築」表現を完成 1 年超または既居住物件で使用しているもの

---

## 9. プロップテックの AI ガバナンス

### 9.1 日本の AI 規制アプローチ — ソフトロー

日本は EU の AI Act のような horizontal な拘束力のある AI 法を持
たず、**ソフトロー** によるガバナンスを基調とする:

* **AI事業者ガイドライン**(経済産業省 / 総務省、2024年)— 法的
  拘束力なし;原則ベース
* **AI戦略会議 + AI推進計画** — 内閣府主導
* **個人情報保護法のプロファイリング規制**(令和2年改正)— 個人
  関連情報の規律新設

### 9.2 個情法 + AI

* 個情法には EU GDPR 第22条に相当する自動意思決定規制は明示的
  にはない
* **個人関連情報** — 第三者提供時の本人同意取得が新設(令和2年
  改正)
* **要配慮個人情報** — 取得時の本人同意が必須(信条 + 病歴 +
  犯罪歴等)

### 9.3 入居者審査における差別禁止

日本には包括的な反差別法がないが、以下が関連する:

* **憲法第14条** — 法の下の平等(国家との関係)
* **障害者差別解消法** — 民間事業者への合理的配慮義務(令和3年
  改正で義務化)
* **アイヌの人々の誇りが尊重される社会を実現するための施策の推進
  に関する法律** — アイヌ民族
* **本邦外出身者に対する不当な差別的言動の解消に向けた取組の
  推進に関する法律(ヘイトスピーチ解消法)**
* **人種等を理由とする入居拒否** は差別解消法・東京都人権尊重
  条例等の枠組み下で問題視

### 9.4 EU AI Act の域外適用

EU 居住者を対象にする日本企業:
* 入居者審査(クレジットスコアリング) は AI Act 附属書 III §5(b)
  下で High Risk 該当の可能性
* Cyrenza は GPAI インテグレーター(第25条)としての位置付け

---

## 10. データ・レジデンシー + ホスティング

### 10.1 日本住宅不動産事業者向け利用可能リージョン

* **東京** — `ap-northeast-1`(日本テナント既定)
* **大阪** — `ap-northeast-3`(オプション)
* **シンガポール** — `ap-southeast-1`(オプション)
* **東京 + バックアップ** — 高可用性オプション

### 10.2 個情法 + 越境データ移転

* **個情法第28条** — 第三国移転は (i) 本人同意 (ii) 同等水準国 (iii)
  基準適合体制(SCCs類似)のいずれかが必要
* AI 推論の越境利用はテナント設定 `cross_border_inference_consent`
  に従う

### 10.3 テナントデータの分離

* **マルチテナント分離** — プラットフォームレベル(PostgreSQL Row-
  Level Security + Weaviate テナント分離 + テナント別暗号化)
* **物件 / 取引レベルのスコープ** — 同一テナント内
* **監査ログ** — 改ざん不能な保存

---

## 11. 認証 + 監査

* **SOC 2 Type II** — 年次監査;NDA 下で報告書提供
* **ISO 27001:2022** — 有効
* **ISO 27018:2019** — 有効
* **ISMS適合性評価制度(JIPDEC)** — 整合
* **個人情報保護マネジメント(JIS Q 15001)** — 整合
* **犯収法準拠の保存** — 7年監査ログ既定保存
* **JAREA 鑑定評価基準 + RICS Red Book Global Standards** —
  鑑定ワークフローの互換性確認

---

## 12. 契約条項

日本住宅不動産顧客との Master Service Agreement (MSA) において:

1. **個人情報保護法に準拠した個人情報取扱い委託契約** — 厳格基準
2. **監査権** — 顧客による年次監査 + 合理的事由による随時監査
3. **データ・ローカライゼーション** — 東京(`ap-northeast-1`)既定;
   契約上拘束
4. **犯収法準拠の保存** — 7年既定;早期削除のロック
5. **REINS / 35条 / 37条書面 監査トレイル** — 仲介活動の構造化
   記録
6. **解除権** + **データ・ポータビリティ** + **引渡し** — 標準
   フォーマット(JSON、CSV、DOCX、XLSX)
7. **保険** — 業務上過失賠償 + サイバー + データ漏洩 を市場水準で
8. **再学習禁止** — 明示条項:顧客データを基盤モデル(OpenAI /
   Anthropic / Google を含む)の再学習に使用しない

---

## 13. 弁護士向け検証チェックリスト

| # | 確認事項 | ステータス |
|---|---|---|
| 1 | 宅地建物取引業法第3条免許制度 + 専任宅建士配置義務(5名に1名)の正確性 | 要確認 |
| 2 | 35条重要事項説明 + 37条書面の引用の正確性 | 要確認 |
| 3 | REINS 登録期日(専属専任 5営業日 / 専任 7営業日)の正確性 | 要確認 |
| 4 | 報酬規制(国土交通大臣告示第1552号)の正確性 + 800万円以下空き家特例の引用 | 要確認 |
| 5 | 不動産登記法 + 対抗要件主義(民法第177条)の整合性 | 要確認 |
| 6 | 多層的税制(登録免許税 + 不動産取得税 + 固定資産税 + 都市計画税)の整合性 | 要確認 |
| 7 | 借地借家法第26条 + 第28条正当事由 + 第32条賃料増減請求の整合性 | 要確認 |
| 8 | 賃貸住宅管理業法(2020年)200戸登録要件の整合性 | 要確認 |
| 9 | 建築物省エネ法(令和7年4月省エネ基準適合義務化)の整合性 | 要確認 |
| 10 | 犯収法第4条取引時確認 + 200万円超基準 + 7年保存 + JAFIC届出の整合性 | 要確認 |
| 11 | 景品表示法 + 不動産公正競争規約(必要表示事項 + 80m=1分等)の整合性 | 要確認 |
| 12 | 民法契約不適合責任(2020年改正)の引用の正確性 | 要確認 |
| 13 | EU AI Act 域外適用の妥当性 | 要確認 |
| 14 | 個情法第28条越境データ移転 + プロファイリング規制の整合性 | 要確認 |
| 15 | MSA 契約条項(責任限定、保険、データ・ローカライゼーション)の妥当性 | 要確認 |

---

## 14. 附録

### 附録 A — 用語集

* **AML / CDD / EDD** — マネー・ローンダリング対策 / 顧客確認
  / 強化された顧客確認
* **BELS** — Building-Housing Energy-efficiency Labeling System
* **JAFIC** — Japan Financial Intelligence Center(警察庁)
* **JAREA** — 公益社団法人日本不動産鑑定士協会連合会
* **JIPDEC** — 一般財団法人日本情報経済社会推進協会
* **PEP** — 外国 PEPs(Politically Exposed Persons)
* **REINS** — Real Estate Information Network System(指定流通
  機構)
* **ZEH** — Net Zero Energy House
* **業者免許** — 宅地建物取引業免許(都道府県知事 / 国土交通大臣)
* **公正競争規約** — 不動産の表示に関する公正競争規約(全国不動
  産公正取引協議会連合会)
* **司法書士** — 登記専門職(司法書士法)
* **重要事項説明** — 宅建業法第35条に基づく契約締結前の説明義務
* **取引時確認** — 犯収法第4条に基づく顧客確認
* **専任宅建士** — 専任の宅地建物取引士(法第31条の3)
* **賃貸住宅管理業者** — 賃貸住宅管理業法に基づく登録業者(200
  戸以上)
* **媒介契約** — 専属専任媒介 / 専任媒介 / 一般媒介の3類型
* **不動産鑑定士** — 不動産鑑定評価法に基づく登録専門職

### 附録 B — 連絡先

* **Cyrenza 個人情報保護管理者** — 個人情報取扱委託契約で連絡
* **Cyrenza セキュリティチーム** — MSA で連絡
* **緊急対応(セキュリティインシデント)** — 24/7 ホットライン
  (個人情報取扱委託契約に記載)
* **residential-diligence@cyrenza.com** — 住宅不動産部門コンプ
  ライアンス
* **privacy@cyrenza.com** — 個情法関連照会

---

**ステータス:** ドラフト — 日本の不動産法専門弁護士による外部
レビューを保留中。検証チェックリスト(15項目)は第13節に記載。

**日付:** 2026年5月

---

## English Summary

This document is the Japan Residential Real Estate compliance
narrative for Cyrenza, the AI platform serving Japanese residential
real estate brokerage companies (宅地建物取引業者), licensed real
estate transaction agents (宅地建物取引士), residential property
managers (賃貸住宅管理業者), and certified real estate appraisers
(不動産鑑定士).

**Frameworks addressed:**

1. **Broker licensing + conduct** — Real Estate Brokerage Act
   (宅地建物取引業法 / Takken-gyou-hou, Law No. 176 of 1952);
   Prefectural Governor / MLIT Minister licensing tiers; Takken-shi
   (qualified real estate transaction agent — exclusive authority
   to deliver Article 35 Important Matters Explanation and to
   sign/seal the Article 37 Written Document); 5-year licence
   renewal cycle; one full-time Takken-shi per 5 staff at each
   office (Article 31-3); commission caps under MLIT Notification
   No. 1552 (3% + JPY 60,000 above JPY 4m for sales)
2. **REINS (Real Estate Information Network System)** — mandatory
   listing platform for full-exclusive listing agreements
   (5 business days) and exclusive listing agreements (7 business
   days)
3. **Important Matters Explanation (35条書面 / Juuyou-Jikou-
   Setsumei-sho)** — mandatory pre-contract disclosure read aloud
   by Takken-shi and signed (with their official seal); IT-based
   delivery permitted since 2017
4. **Property transfer mechanics** — Real Estate Registration Act
   (不動産登記法); recordation system at Houmu-kyoku (Legal Affairs
   Bureau); Article 177 Civil Code "registration as a perfection
   requirement against third parties" — note: NO Torrens-style
   indefeasibility (departure from UK / AU / SG / HK Torrens
   models); Shihou-shoshi (judicial scrivener) holds exclusive
   right to file registrations
5. **Tax** — multi-layered: Registration License Tax (登録免許税)
   + Real Estate Acquisition Tax (不動産取得税, 3% standard) +
   annual Fixed Asset Tax (固定資産税, 1.4% standard) + City
   Planning Tax (都市計画税, 0.3% in urbanisation areas);
   short-term capital gains 39.63% (≤ 5 years), long-term
   20.315% (> 5 years), with JPY 30m residential-sale exemption
6. **Tenant protection** — Land and Building Lease Act (借地借家法,
   Law No. 90 of 1991): strongly tenant-protective; Article 26
   automatic renewal; Article 28 just-cause requirement for
   non-renewal; Article 32 reciprocal rent-adjustment right
   (cannot be excluded by clause); 2000 Fixed-term Lease (定期
   借家) reform creates an updateable opt-out path; 2020
   Residential Property Management Business Act (賃貸住宅管理業法)
   introduces registration regime for managers of ≥ 200 units
7. **Energy + sustainability** — Building Energy Conservation Act
   (建築物省エネ法); from April 2025, all new dwellings + non-
   residential buildings subject to mandatory energy efficiency
   standards; BELS (Building-Housing Energy-efficiency Labeling
   System) provides 1-5 star ratings; ZEH roadmap targets average
   ZEH for new dwellings by 2030
8. **AML** — Act on Prevention of Transfer of Criminal Proceeds
   (犯収法, Law No. 22 of 2007); brokers are designated business
   operators (特定事業者); CDD on contract conclusion + cash
   transactions exceeding JPY 2 million; 7-year retention; STR
   filing to JAFIC (Japan Financial Intelligence Center, National
   Police Agency); supervisory authority is MLIT and Prefectural
   Governors; sanctions framework via FEFTA + Asset Freezing Act
   + UN consolidated list
9. **Consumer protection** — Act against Unjustifiable Premiums
   and Misleading Representations (景品表示法) + Real Estate
   Display Code (不動産公正競争規約); mandatory listing items
   (location, transit, area, walking distance at 80m=1 minute,
   build date, price, transaction type); restricted superlatives
   ("complete", "absolute", "best"); 2020 Civil Code reform
   replaces hidden-defect liability with non-conformity-with-
   contract liability (契約不適合責任)
10. **AI Act compliance** — tenant-screening / credit-scoring usage
    classified HIGH RISK (Annex III §5(b)) where EU residents in
    scope; FRIA + human oversight required for deployers;
    domestic Japan governance via voluntary AI Business Operator
    Guidelines (AI事業者ガイドライン, METI/MIC, 2024)
11. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
    27018:2019; alignment with ISMS Conformity Assessment
    Scheme + JIS Q 15001 Personal Information Protection
    Management

**Japan-specific notes:**

* Takken-shi exclusivity (only a Takken-shi can deliver 35条
  explanation + sign 37条 written document) is a fundamental
  design constraint — Cyrenza generates DRAFT 35条 documents
  marked for Takken-shi review before delivery; reviewer flags
  drafts purporting to be final
* Article 177 Civil Code "registration as perfection requirement"
  combined with NO public-faith doctrine creates need for title
  insurance / extensive due diligence — Cyrenza supports via
  registry-extract processing
* Borrower-protective Land and Building Lease Act Article 32
  rent-adjustment right CANNOT be excluded by clause in standard
  lease (only excludable in specific Fixed-term Lease structure
  meeting form requirements) — reviewer flags non-conforming
  drafts
* Tokyo (`ap-northeast-1`) is default region for Japanese tenants;
  cross-border to US blocked by default; opt-in via tenant parameter
* Japan does NOT have an Article-22-equivalent automated-
  decision rule under Personal Information Protection Act, but
  2020 reform introduced "personal-related information" (個人関連
  情報) third-party-transfer consent; Cyrenza tenant-screening
  follows international best practice avoidance of protected
  characteristics

**Contractual representations:**

* Personal Information Processing Agreement (個人情報取扱い委託
  契約) under Act on the Protection of Personal Information
* AML-compliant 7-year retention default
* REINS / 35条 / 37条 audit trail support for broker activity
* Hosting in Tokyo (`ap-northeast-1`) with no transfer outside
  Japan without explicit opt-in
* No reuse of tenant data for training (Cyrenza OR foundation
  models)
* Annual right-to-audit + ad-hoc audit rights

**Status:** DRAFT — outside Japanese real-estate-law counsel
review pending. Verification checklist (15 items) provided in
section 13.

**Date:** May 2026
