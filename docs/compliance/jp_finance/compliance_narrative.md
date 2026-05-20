# Cyrenza — 日本の金融サービス事業者向けコンプライアンス（投資銀行・アセットマネジメント・PE/VC）

**ステータス:** ドラフト（顧客への配布前に、金融商品取引法・銀行法
および個人情報保護法に強い日本の法律事務所による確認を要する）
**最終更新:** 2026年5月
**適用範囲:** 金融庁（FSA: Financial Services Agency）の監督下にある
日本の金融サービス事業者向けの Cyrenza プラットフォームのコンプライ
アンス — 第一種金融商品取引業者（投資銀行・証券会社）、第二種金融
商品取引業者、投資運用業者、投資助言・代理業者、銀行（銀行法上の
銀行）、信託銀行、保険会社（保険業法上の保険会社）、東京証券取引所
（TSE/JPX）上場会社およびそのコーポレートファイナンス・アドバイザー、
プライベート・エクイティ・ファンド、ベンチャー・キャピタル・ファンド、
M&A アドバイザリーブティック
**想定読者:** 顧客企業のチーフ・コンプライアンス・オフィサー、
個人情報保護管理者、チーフ・リスク・オフィサー、社内法務、金融庁
監督官、監査法人

---

## 1. 概要

本書は、金融庁（FSA）、証券取引等監視委員会（SESC）、日本取引所
グループ（JPX/TSE）、公正取引委員会（JFTC）等の監督下にある
日本の金融サービス事業者が、AI プラットフォームを業務に活用する際の
規制および職業上の要件に関する Cyrenza のコンプライアンス・ポジション
を説明するものである。

Cyrenza は、業種別専門化（法律、金融、保険、商業用不動産、住宅用
不動産、コンサルティング、マーケティング、ビジネスオペレーション）
を備えた SaaS 型生成 AI プラットフォームであり、187 以上の専門
エージェントを有する。

**規制および職業上の参照枠組み:**

1. **金融商品取引法（金商法 — Kin-shou-hou — 法律第25号、1948年）**
   — 証券・市場・金融商品取引業全般の中核法
2. **会社法（Kaisha-hou — 法律第86号、2005年）** — 会社法上の
   ディスクロージャー、取締役の善管注意義務、株主総会、組織再編
3. **銀行法（Bank-hou — 法律第59号、1981年）** — 銀行業
   ライセンスおよび監督
4. **保険業法** — 保険業ライセンスおよび監督
5. **東京証券取引所（TSE）有価証券上場規程** + **TSE コーポレート
   ガバナンス・コード（2024年改訂版）** — プライム／スタンダード／
   グロースの3市場区分
6. **TDnet（Timely Disclosure network）** — TSE 適時開示システム
7. **EDINET（Electronic Disclosure for Investors' NETwork）** —
   FSA 電子開示システム（有価証券報告書（yuho）等）
8. **犯罪による収益の移転防止に関する法律（犯収法 — Han-shu-hou —
   法律第22号、2007年）** — マネーロンダリング対策
9. **国家公安委員会・警察庁傘下の Japan Financial Intelligence
   Center（JAFIC — 日本版 FIU）** — 疑わしい取引届出（STR）の
   受領機関
10. **外国為替及び外国貿易法（外為法 — Gaitame-hou — 法律第228号、
    1949年）** + 2019年・2020年改正による事前届出制度（FDI スクリー
    ニング）
11. **個人情報の保護に関する法律（個情法 — Ko-jou-hou — 法律第57号、
    2003年、2022年改正施行）** + 個人情報保護委員会（PPC）ガイドライン
12. **政府の AI 戦略 2024（経済産業省 + 総務省）** + AI 利活用
    ガイドライン + AI 事業者ガイドライン（METI + MIC、2024年）
13. **金融庁「AI ディスカッション・ペーパー」（2024年）** + **金融庁
    「金融分野における AI 活用に関する有識者検討会」報告書（2024年）**
14. **情報セキュリティマネジメントシステム（ISMS — JIS Q 27001）** +
    **プライバシーマーク（PrivacyMark — JIS Q 15001）** — 日本固有の
    認証

---

## 2. 監督当局および規制枠組み（FSA + SESC + JPX + JFTC）

### 2.1 FSA を中心とする分野別監督

日本の金融監督は、業態別の縦割り構造を採用している:

* **金融庁（FSA）** — 銀行・証券・保険の総合的な監督官庁。金商法・
  銀行法・保険業法等の所管。検査局＋監督局の組織で監督
* **証券取引等監視委員会（SESC — Shouken Torihiki-tou Kanshi
  Iinkai）** — FSA に置かれた市場監視機関。インサイダー取引・相場
  操縦・有価証券報告書虚偽記載等の調査・告発
* **日本取引所グループ（JPX）/ 東京証券取引所（TSE）** — 第一線の
  上場規制・適時開示監督機関
* **公正取引委員会（JFTC — Kosei Torihiki Iinkai）** — 独占禁止法
  および企業結合審査（M&A の競争法審査）
* **日本銀行（BOJ）** — 中央銀行・最後の貸し手・金融システム安定
* **個人情報保護委員会（PPC — Kojin Joho Hogo Iinkai）** — 個情法
  の所管（FSA との分野別ガイダンス調整）
* **JAFIC（Japan Financial Intelligence Center — 日本版 FIU）** —
  国家公安委員会・警察庁傘下；STR の受領機関

### 2.2 Cyrenza の規制上のポジション

Cyrenza は、いかなる金商法上の業者、銀行、保険会社にも該当しない。
規制対象事業者は引き続き Cyrenza を利用する顧客企業である。

**金融機関のシステム外部委託に関する FSA 監督指針:**

1. **「外部委託」の判定** — Cyrenza の利用が FSA 監督指針上の
   「外部委託」に該当するか、また「重要な外部委託」に該当するかを
   顧客企業側で判定する必要がある。重要な外部委託に該当する場合、
   委託先管理体制の整備、定期的なモニタリング、業務継続体制（BCP）
   の確保等の追加義務が発生する。
2. **委託先管理台帳** — 全ての外部委託先（重要委託・非重要委託の
   双方）を台帳記録する必要がある。Cyrenza は台帳記入用テンプレ
   ートを提供する。
3. **再委託（sub-outsourcing）の事前通知** — 重要な再委託の変更
   は事前通知が必要。Cyrenza の DPA には、ファウンデーション・
   モデル・プロバイダーの変更に関する事前通知条項を含む。
4. **監査権** — 顧客企業＋ FSA の監査権を契約に明記。
5. **退出計画（Exit plan）** — 委託契約終了時のデータ移行・削除に
   関する計画を契約に明記。標準フォーマット（DOCX、XLSX、JSON、
   CSV）でのデータ・ポータビリティを保証。

### 2.3 FSA の AI 活用に関する監督期待

* **金融庁「AI ディスカッション・ペーパー」（2024年）** — 金融分野
  における AI 活用に関する FSA の論点整理：
  * モデル・リスク管理（モデル開発・検証・運用・監視のライフサイクル）
  * データ品質・データガバナンス
  * 説明可能性・透明性
  * 顧客保護・公正性
  * サードパーティ AI のリスク管理
  * インシデント管理・報告
* **金融庁「金融分野における AI 活用に関する有識者検討会」報告書
  （2024年）** — より詳細な業態別期待

Cyrenza は以下の機能により、これらの期待に対応する:
* **プロベナンス・マーカー**（PROV / WEB / FACT / CONSULT）— 全ての
  事実主張を出典に紐付け、説明可能性・監査可能性を確保
* **レビュア・エージェント** — 全アーティファクトに対する業界専門
  レビュー；`review_status` を記録
* **監査ログ** — ツール呼び出し、モデル呼び出し、アーティファクト
  生成をテナント＋ユーザー属性付きで記録
* **デフォルト人間関与（HITL）** — 顧客向け完全自動化判断は行わ
  ない；出力は事業者側のレビューを必要とする
* **モデル登録簿＋階層システム** — basic / standard / advanced /
  expert / frontier の階層およびフォールバック・チェーン

---

## 3. 市場行為規制（金商法第6章＋第6章の2＋インサイダー取引規制）

### 3.1 市場行為規制の枠組み

* **金商法第157条** — 不公正取引行為（虚偽表示・市場操作の禁止）
* **金商法第158条** — 風説の流布・偽計取引
* **金商法第159条** — 相場操縦行為の禁止
* **金商法第166条** — 会社関係者のインサイダー取引規制
* **金商法第167条** — 公開買付者等関係者のインサイダー取引規制
* **金商法第27条の23 + 27条の25** — 大量保有報告制度（5%報告 +
  1%変動報告 — 大量保有者ディスクロージャー制度）
* **金商法第24条の6** — 会社関係者の保有株式・売買の届出制度
* **SESC + FSA の調査・告発権限** — 刑事罰最高 1,000万円 +
  10年以下の懲役

### 3.2 Cyrenza 内のインサイダー情報取扱い

M&A アドバイザリー、IPO 引受、TOB（公開買付）防衛等の機微な
案件に Cyrenza を利用する場合、金商法第166条＋第167条のインサイダー
取引規制が適用される。

Cyrenza は以下により対応:

* **マルチテナント分離** — PostgreSQL 行レベル・セキュリティ
  （RLS）+ Weaviate テナント別分離 + テナント別暗号化
* **マター（案件）レベル分離（情報遮断壁 / Chinese Walls）** —
  同一テナント内における、セルサイド／バイサイド・チームの分離；
  引受／リサーチ・チームの分離；M&A アドバイザリー／ファイナンス
  チームの分離
* **監査ログの不変性** — 全てのマター越境アクセスを不変監査ログ
  に記録
* **インサイダー情報インデックス** — テナント管理者は案件をインサイ
  ダー情報含有としてマーキング可能；金商法第166条管理対象者リスト
  への登録に活用

### 3.3 適時開示義務（金商法第24条系列＋ TSE 適時開示）

TSE 上場会社の顧客企業に対しては、TSE 有価証券上場規程＋金商法
第24条系列により、重要事実の適時開示（TDnet 経由）が要求される。

Cyrenza の決算短信、業績予想修正、重要事実開示文書、TOB 関連
書類等の起案エージェントは、即時性＋正確性＋網羅性の基準への
適合を支援する。

---

## 4. マネーロンダリング対策（犯収法＋ JAFIC への STR）

### 4.1 金融機関の特定事業者該当性

日本の金融サービス事業者は、犯収法第2条第2項の「特定事業者」に
該当し、以下の義務を負う:

* **取引時確認（KYC）** — 犯収法第4条
* **取引記録等の保存義務** — 犯収法第6条 + 第7条
* **疑わしい取引の届出** — 犯収法第8条（STR の JAFIC への届出）
* **コルレス契約締結時の通知義務** — 犯収法第9条
* **外国 PEP（Politically Exposed Persons）に対する厳格な顧客
  管理措置** — 犯収法施行規則
* **記録保存期間: 7年間**（取引終了時から起算）— 犯収法第6条第2項

リスクベース・アプローチに関しては、FSA「マネーロンダリング・
テロ資金供与対策に関するガイドライン」（2018年制定、定期改訂）
が詳細を規定。

### 4.2 Cyrenza のマネロン対策への貢献

* **KYC 起案＋レビュー** — `legal-client-onboarding` および
  `finance-client-onboarding` エージェントは、構造化された KYC
  ファイル（PEP スクリーニング、制裁リスト・スクリーニング
  — UN、EU、米 OFAC、日本独自リスト）を生成
* **リスク・レーティング・テンプレート** — 国・顧客・商品・チャネル
  別のリスク評価＋根拠の文書化
* **監査証跡** — 全ての顧客管理措置をタイムスタンプ＋レビュア
  情報付きで記録
* **STR 起案テンプレート** — JAFIC 届出フォーマットに沿った構造化
  テンプレート（届出自体は事業者側の責任）
* **制裁リスト連携**（オプション）

**重要:** Cyrenza は、疑わしい取引の判定に関するコンプライアンス
担当者の判断を代替するものではない。JAFIC への STR 届出は、社内
エスカレーション体制下における事業者側の判断責任である。

### 4.3 マネロン関連データ保存

Cyrenza は、KYC ファイル＋顧客管理措置文書＋ STR 草案について
**7年間**のデフォルト保存期間を設定し、保存期間内の早期削除を
ブロックする。

---

## 5. 公開買付（TOB）規制 — 金商法第27条の2〜27条の22-4

TSE 上場会社を対象とする M&A 取引の場合、金商法上の TOB 規制が
適用される:

* **金商法第27条の2 第1項** — 議決権の3分の1超の取得時の市場外
  取引における強制的公開買付規制
* **TOB 期間: 20〜60営業日**（金商法第27条の5）
* **公開買付届出書（Tender Offer Statement）+ 公開買付説明書
  （Tender Offer Notification）** の提出
* **金商法第27条の10** — 対抗的公開買付の取扱い
* **会社法第785条系列** — 組織再編における株式買取請求権
* **会社法第179条以下** — 特別支配株主による株式売渡請求（90%
  スクイーズアウト）

注: 日本の TOB 規制には、UK Rule 21 のような明示的な「妨害行為
禁止」原則は存在しない。代わりに、対象会社取締役の善管注意義務
（会社法第330条＋民法第644条）＋ TSE コーポレートガバナンス・
コード上のソフトロー的期待が機能する。

**2024年 TOB 規制改正案（FSA 検討）** — 強制公開買付の対象範囲
拡大＋開示強化が検討中。

Cyrenza は M&A ワークフローに対し以下を提供:
* `system-reviewer-finance-ma`（日本管轄オーバーレイ）— 公開買付
  届出書、対抗提案書、フェアネス・オピニオン、第三者委員会報告書
* TOB 規制フォーマット要件に整合した起案テンプレート
* 情報遮断壁メカニズム

---

## 6. 外為法（FEFTA）— 対内直接投資スクリーニング

外為法の2019年改正＋2020年施行政令により、対内直接投資の事前届出
制度が大幅に強化された:

* **コア業種（核心 — 12業種）** — 武器、航空機、宇宙、原子力、
  サイバーセキュリティ、電力、ガス、水道、石油、通信、鉄道、
  上場会社の指定業種（指定業種リストは継続更新）
* **事前届出義務の対象** — 外国投資家による上場会社の1%以上取得；
  非上場会社の取得（一定の例外あり）
* **審査期間** — 通常30日；コア業種で延長可能
* **2024年改正** — 経済安全保障推進法との連携強化

Cyrenza の M&A／投資アドバイザリー・エージェントは、外為法事前
届出該当性のチェックリスト＋届出書起案テンプレートを提供する。

---

## 7. AI ガバナンス — AI 戦略 2024 + 業態別ガイドライン

### 7.1 日本の AI ガバナンス枠組み

日本は、ハードロー型ではなく**原則ベース＋ソフトロー型**の AI
ガバナンスを採用する:

* **AI 戦略 2024（内閣府）** — 国家レベルの AI 戦略
* **AI 事業者ガイドライン（METI + MIC、2024年）** — AI 開発者・
  提供者・利用者向けの統合ガイドライン（旧「AI 利活用ガイドライン」
  ＋「AI 開発ガイドライン」を統合）
* **金融庁「AI ディスカッション・ペーパー」（2024年）** + **金融分野
  における AI 活用に関する有識者検討会報告書（2024年）**
* **個人情報保護委員会（PPC）AI 関連ガイダンス** — 個情法上の AI
  関連論点（生成 AI、自動意思決定、データ最小化）

### 7.2 業態別の FSA 監督期待

* **金融機関に対する監督指針（中小規模）/ 主要行向け監督指針** —
  外部委託管理＋システム・リスク管理の文脈で AI 活用に言及
* **保険会社向けの総合的な監督指針** — 保険分野 AI 活用への期待
  （IA-equivalent ガイダンス）

### 7.3 Cyrenza の整合性

Cyrenza は以下に整合する:
* **AI 事業者ガイドライン（2024年）** — 透明性、説明可能性、
  公正性、安全性、プライバシー、セキュリティ、人間中心、教育・
  リテラシー、アカウンタビリティの原則
* **FSA AI ディスカッション・ペーパー** — モデル・リスク管理、
  サードパーティ AI、説明可能性、顧客保護
* **PPC AI ガイダンス** — 個情法整合性

---

## 8. データ・レジデンシー＋ホスティング

### 8.1 日本テナント向けの利用可能リージョン

* **東京** — `asia-northeast1`（日本企業向けデフォルト）
* **大阪** — `asia-northeast2`（冗長性オプション）
* **東京＋大阪 デュアルリージョン** — 高可用性構成
* **シンガポール** — `asia-southeast1`（アジア太平洋冗長性
  オプション）

### 8.2 個情法上の越境データ移転

個情法（2022年改正施行）第28条により、外国にある第三者への個人
データの提供には以下のいずれかが必要:
* 本人同意（明示的）
* 個情法相当法令を有する国（EU、英国等が指定）
* PPC 規則に準拠する体制を整備した第三者

LLM 推論については、ファウンデーション・モデル・プロバイダー
（Anthropic、OpenAI、Google）が主に米国リージョンで運用される。
越境推論には以下が必要:
* テナントの明示的同意（`cross_border_inference_consent` フラグ）
* PPC 規則準拠の同等性確認書（米国側プロバイダーとの DPA）
* モデル提供者との DPA（テナントデータの学習利用禁止；推論
  ウィンドウを超えた保管禁止）

### 8.3 FSA クラウド集中リスク監督

* **FSA 主要行向け監督指針** — クラウド集中リスクの評価
* Cyrenza は複数クラウド・アーキテクチャ（Google Cloud + AWS +
  Azure）に対応
* 退出戦略＋データ・ポータビリティ義務を DPA に明記

---

## 9. 認証＋監査

* **SOC 2 Type II** — 年次監査；報告書は NDA 下で提供
* **ISO 27001:2022（ISMS — JIS Q 27001）** — 取得済み
* **ISO 27018:2019** — 取得済み
* **プライバシーマーク（JIS Q 15001:2017）** — 2026年第3四半期
  目標（日本固有；個情法準拠の証左として日本市場で重視）
* **FISC 安全対策基準（金融機関等コンピュータシステムの安全対策
  基準・解説書）** — ベンダー側ドキュメンテーション・パック作成中；
  金融機関の FISC ベース・チェックリストへの対応支援
* **PCI-DSS** — 該当なし（カードデータを処理しない）
* **FSA 主要行向け監督指針** — クラウド・サービス利用に関する整合性
  ドキュメンテーション・パック

---

## 10. 契約条項（マスター・サービス契約）

FSA・SESC 監督下事業者向け Cyrenza MSA に含まれる主要条項:

1. **FSA 主要行向け監督指針および中小規模金融機関向け監督指針に
   整合した外部委託条項** — 重要な外部委託に該当する場合:
   * FSA アクセス権（監督上の要請に応じた監査・記録アクセス）
   * 再委託先（sub-outsourcing）変更の事前通知
   * 監査権 — 顧客企業による年次監査＋臨時監査
   * 情報セキュリティ義務（FISC 安全対策基準に整合）
   * 業務継続義務
   * 契約終了＋退出計画＋データ・ポータビリティ
2. **銀行法上の守秘義務** — 顧客情報の機密保持義務
3. **個情法（個人情報保護法）処理委託条項** — Cyrenza は個情法
   上の「委託先」として行為；事業者は引き続き個情法上の事業者
4. **金商法上のインサイダー情報取扱条項** — 第166条管理対象者
   リスト記載＋情報遮断壁メカニズム
5. **契約終了＋データ復元** — 30日間のデータ復元期間＋安全削除証明書
6. **保険** — 賠償責任保険＋サイバー保険＋情報漏えい保険を市場
   水準で付保
7. **責任** — 12ヶ月分の手数料を上限；機密保持義務違反、個人情報
   漏えい、故意・重過失については上限なし

---

## 11. 顧問弁護士による検証チェックリスト

| # | 検証項目 | ステータス |
|---|---|---|
| 1 | 金商法・会社法・銀行法・保険業法の引用の正確性 | 未検証 |
| 2 | FSA 主要行向け監督指針・中小規模金融機関向け監督指針との整合性 | 未検証 |
| 3 | 「重要な外部委託」該当性判定枠組みの妥当性 | 未検証 |
| 4 | 犯収法上の取引時確認＋ KYC 義務の網羅性 | 未検証 |
| 5 | JAFIC への STR 届出（犯収法第8条）プロセス整合性 | 未検証 |
| 6 | 7年間データ保存期間（犯収法第6条第2項）の正確性 | 未検証 |
| 7 | 金商法第166条＋第167条インサイダー取引規制の取扱 | 未検証 |
| 8 | 大量保有報告制度（金商法第27条の23＋27条の25）の正確性 | 未検証 |
| 9 | 公開買付規制（金商法第27条の2〜27条の22-4）参照の正確性 | 未検証 |
| 10 | 外為法対内直接投資事前届出制度の取扱 | 未検証 |
| 11 | TSE コーポレートガバナンス・コード（2024年改訂版）への整合性 | 未検証 |
| 12 | 個情法第28条越境移転規制への整合性 | 未検証 |
| 13 | AI 事業者ガイドライン（2024年 METI + MIC）整合性 | 未検証 |
| 14 | FSA AI ディスカッション・ペーパー（2024年）＋有識者検討会報告書整合性 | 未検証 |
| 15 | FISC 安全対策基準＋プライバシーマーク取得ロードマップの妥当性 | 未検証 |

---

## 12. 別紙

### 別紙 A — 用語集

* **FSA** — Financial Services Agency（金融庁）
* **SESC** — Securities and Exchange Surveillance Commission
  （証券取引等監視委員会）
* **JPX / TSE** — Japan Exchange Group / Tokyo Stock Exchange
  （日本取引所グループ／東京証券取引所）
* **JFTC** — Japan Fair Trade Commission（公正取引委員会）
* **BOJ** — Bank of Japan（日本銀行）
* **PPC** — Personal Information Protection Commission
  （個人情報保護委員会）
* **JAFIC** — Japan Financial Intelligence Center（日本版 FIU；
  国家公安委員会・警察庁）
* **金商法 / FIEA** — Financial Instruments and Exchange Act
  （金融商品取引法）
* **会社法 / Companies Act** — Kaisha-hou（法律第86号、2005年）
* **銀行法 / Banking Act** — Bank-hou（法律第59号、1981年）
* **犯収法 / Han-shu-hou** — 犯罪による収益の移転防止に関する法律
* **外為法 / FEFTA** — Foreign Exchange and Foreign Trade Act
  （外国為替及び外国貿易法）
* **個情法 / APPI** — Act on the Protection of Personal Information
  （個人情報の保護に関する法律）
* **EDINET** — FSA 電子開示システム
* **TDnet** — TSE Timely Disclosure network（適時開示システム）
* **yuho（有報）** — 有価証券報告書
* **FISC** — The Center for Financial Industry Information Systems
  （金融情報システムセンター）
* **ISMS** — Information Security Management System（JIS Q 27001）
* **プライバシーマーク** — PrivacyMark（JIS Q 15001）
* **DPA** — Data Processing Agreement（データ処理契約）
* **TIA** — Transfer Impact Assessment（移転影響評価）
* **STR** — Suspicious Transaction Report（疑わしい取引届出）
* **PEP** — Politically Exposed Persons（重要な公的地位を有する者）

### 別紙 B — 連絡先

* **Cyrenza 個人情報保護管理者** — DPA に記載
* **Cyrenza セキュリティ運用** — MSA に記載
* **緊急連絡先（24/7）** — DPA に記載
* **東京リージョン運用責任者** — MSA に記載

---

## 13. English Summary

This document is the Japan Finance compliance narrative for Cyrenza,
the AI platform serving Japanese financial-services firms supervised
by the FSA (Financial Services Agency) — investment banks, asset
managers, PE/VC firms, M&A advisers, banks, insurers, and TSE-listed
corporates.

**Frameworks addressed:**

1. **Securities + corporate law** — FIEA (金商法 — Kin-shou-hou,
   Act No. 25 of 1948); Companies Act (会社法 — Kaisha-hou, Act
   No. 86 of 2005); Cabinet Office Ordinance on Disclosure of
   Corporate Affairs; EDINET filing system
2. **Banking + insurance** — Banking Act (銀行法, Act No. 59 of
   1981); Insurance Business Act
3. **Listing + governance** — TSE Corporate Governance Code (2024
   revision); 3-segment market structure (Prime / Standard / Growth);
   TDnet timely disclosure
4. **Market conduct** — FIEA Article 157 (false statements +
   manipulation); Article 166 (insider dealing); Article 167 (tender-
   offer insider); Article 27-23 + 27-25 (Substantial Shareholder
   Notification — Daiyo-mei); SESC + FSA enforcement
5. **AML** — Han-shu-hou (犯収法 — Crime Prevention Money Laundering
   Act, Act No. 22 of 2007); JAFIC (Japan Financial Intelligence
   Center, under National Police Agency); 7-year retention (Article
   6 paragraph 2 Han-shu-hou); STR filing under Article 8
6. **Tender-offer regime** — FIEA Articles 27-2 to 27-22-4; mandatory
   TOB at 1/3 voting rights off-market acquisition; 20-60 business
   day TOB period; no Rule-21-equivalent frustrating-action
   prohibition (board fiduciary duty + soft-law CG Code only); 2024
   TOB reform proposals (extending mandatory TOB scope + revising
   disclosure)
7. **FDI screening** — FEFTA (Gaitame-hou — Foreign Exchange and
   Foreign Trade Act); 2019/2020 amendments strengthened pre-
   notification regime for core sectors (12 industries: weapons,
   aircraft, cybersecurity, power, gas, water, oil, telecommunications,
   railways, listed-company designated industries); 2024 amendments
   coordinate with Economic Security Promotion Act
8. **Outsourcing** — FSA Comprehensive Supervisory Guidelines for
   Major Banks + SME Financial Institutions; material-outsourcing
   classification; FISC Security Standards as detailed implementation
9. **AI governance** — Soft-law principles-based approach; AI
   Strategy 2024; AI Business Operator Guidelines (METI + MIC, 2024
   — integrating prior AI Utilization + Development Guidelines); FSA
   AI Discussion Paper (2024); FSA AI Expert Roundtable Report
   (2024); PPC AI guidance; no EU-AI-Act-equivalent hard law
10. **Data residency** — Tokyo (`asia-northeast1`) is default region;
    cross-border under APPI Article 28 (3 routes: explicit consent,
    adequacy-equivalent country, PPC-rule-compliant recipient
    measures)
11. **Certifications** — SOC 2 Type II, ISO 27001:2022 (ISMS — JIS Q
    27001), ISO 27018:2019; PrivacyMark (JIS Q 15001) target Q3
    2026 (Japan-specific market expectation); FISC Security
    Standards alignment package available

**Japan-specific notes:**

* JFIU-equivalent FIU is JAFIC (Japan Financial Intelligence Center),
  housed under the National Police Agency rather than as part of FSA
  or as a stand-alone unit; STR filing is via JAFIC's online portal
  under Han-shu-hou Article 8
* Han-shu-hou retention is 7 years (longer than SG 5y / HK 5y / EU
  5-10y); Cyrenza configures default 7-year retention for KYC + STR
  drafts
* TSE Corporate Governance Code (2024 revision) introduced Prime
  market 2/5 independent directors + gender diversity targets;
  Cross-shareholding disclosure (CG Code Principle 1.4) remains
  Japan-distinctive
* Statutory auditor (kansa-yaku) — Japanese-unique non-director
  monitor role; relevant for governance-advisory drafting
* No EU-AI-Act-equivalent hard law in Japan; FSA AI Discussion
  Paper + AI Business Operator Guidelines provide soft-law
  expectations

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls)
  for sell-side / buy-side / underwriter / research separation —
  critical for FIEA Article 166 + 167 insider-trading compliance
* Default hosting in `asia-northeast1` (Tokyo); EU/US transfers
  blocked by default; opt-in via tenant parameter
* Foundation-model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Outsourcing-grade contract aligned with FSA Comprehensive
  Supervisory Guidelines + FISC Security Standards
* Hosting commitment in Tokyo region; no transfer outside Japan
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights for FSA + SESC
* Reversibility — 30 days post-termination
* Liability: capped at 12 months of fees; uncapped for breach of
  confidentiality + personal-data breach + wilful misconduct

**Status:** DRAFT — outside Japanese banking-law counsel review
pending. Verification checklist (15 items) provided in section 11.

**Date:** May 2026
