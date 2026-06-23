# Cyrenza — 日本のマーケティングエージェンシー及びインハウス・マーケティングチーム向けコンプライアンス・ナラティブ

**ステータス:** ドラフト（クライアント配布前に、広告法・景品表示法・個人情報保護法を専門とする日本の弁護士による検証が必要）
**版日:** 2026年5月
**適用範囲:** 日本のマーケティングエージェンシー、広告代理店、PR代理店、パフォーマンス・マーケティングエージェンシー、インフルエンサー・マーケティングエージェンシー、及び日本企業のインハウス・マーケティングチームによる、AIプラットフォームを利用したマーケティング成果物（キャンペーンブリーフ、クリエイティブ・コンセプト、パフォーマンス・プラン、SEO監査、プレスリリース、インフルエンサーブリーフ、AI生成コンテンツ）作成に関するCyrenzaプラットフォームのコンプライアンス
**対象読者:** クライアント企業のCMO／マーケティング責任者／個人情報保護管理者（DPO）／代表取締役／コンプライアンス・オフィサー；AIソリューションを評価するインハウス法務部；外部監査人；JARO／消費者庁／個人情報保護委員会のオブザーバー

---

## 1. エグゼクティブ・サマリー

本書は、AIプラットフォームを利用してマーケティング成果物を作成する日本のマーケティングエージェンシー及びインハウス・マーケティングチームに適用される規制要件に対するCyrenzaのコンプライアンス・ポジションを記載するものである。

Cyrenzaは、業界別特化型（法律、金融、保険、商業不動産、住宅不動産、コンサルティング、マーケティング、ビジネスオペレーション）の187以上の専門エージェントを備えた生成AIのSaaSプラットフォームを提供する。マーケティング・バーティカルには10の専門エージェント（ブランド、パフォーマンス、コンテンツ、SEO、ライフサイクル、インフルエンサー、PR、危機広報、アナリスト・リレーションズ、アワード）と、業界特化型の2つのレビューエージェント（`system-reviewer-marketing-brand`及び`system-reviewer-marketing-performance`）が存在する。

**規制及び専門参照フレームワーク:**

1. **JARO（公益社団法人日本広告審査機構）** — 業界自主規制機関；放送・新聞・雑誌・インターネット広告全般のレビュー；勧告システム
2. **景品表示法（不当景品類及び不当表示防止法、昭和37年法律第134号）** — 消費者庁所管；不当表示の禁止（第5条）；優良誤認・有利誤認・告示指定行為；課徴金制度（第8条、対象売上3%）
3. **不正競争防止法（平成5年法律第47号）** — 第2条第1項第13号誤認惹起行為；第2条第1項第14号信用毀損行為；第2条第1項第20号品質誤認表示
4. **特定商取引に関する法律（昭和51年法律第57号）** — 通信販売規制；電話勧誘販売規制；特定継続的役務提供規制
5. **個人情報の保護に関する法律（平成15年法律第57号、APPI）** — 第27条：第三者提供制限；2020年改正（仮名加工情報導入）；2022年4月施行；個人情報保護委員会所管
6. **特定電子メールの送信の適正化等に関する法律（平成14年法律第26号、特定電子メール法、Anti-Spam Law）** — オプトイン規制；送信者情報表示義務；総務省+消費者庁共管
7. **電気通信事業における個人情報保護に関するガイドライン（総務省告示第152号、2022年6月改訂）** — 通信ID・Cookie等の取扱い
8. **薬機法（医薬品、医療機器等の品質、有効性及び安全性の確保等に関する法律）** — 第66条：誇大広告等の禁止；第68条：未承認医薬品等の広告禁止
9. **健康増進法第65条** — 食品の虚偽誇大表示禁止
10. **AI事業者ガイドライン（経済産業省・総務省、2024年4月公表）** — 任意；高度AIシステムの透明性・公平性・説明責任原則
11. **広告倫理綱領（業種別）** — 日本広告主協会（JAA）綱領；日本民間放送連盟放送基準；新聞広告倫理綱領；業界別自主基準

---

## 2. 広告自主規制及び景品表示法の枠組み

### 2.1 自主規制機関と統制機関

日本の広告規制は、自主規制と行政規制の二層構造である。

* **JARO（日本広告審査機構）** — 1974年設立；業界自主規制機関；苦情受付・審査・勧告；裁判所のような強制力はないが、業界での権威は高い
* **消費者庁** — 2009年設立；景品表示法執行機関；措置命令・課徴金・公表
* **公正取引委員会（旧景表法所管）** — 2009年に消費者庁へ景表法所管が移管；ただし独占禁止法上の不公正な取引方法（不当顧客誘引）の所管は継続
* **個人情報保護委員会（PPC、Personal Information Protection Commission）** — 個人情報保護法執行；2016年設立；独立行政機関
* **総務省** — 特定電子メール法執行；電気通信事業法所管
* **厚生労働省** — 薬機法執行
* **業界団体** — 日本広告主協会（JAA）、日本広告業協会（JAAA）、日本マーケティング・リサーチ協会（JMRA）、日本インタラクティブ広告協会（JIAA）等

### 2.2 景品表示法の柱

景品表示法（景表法）は日本のマーケティングコンプライアンスの中核である。

1. **第4条（景品類の制限及び禁止）** — 過大景品の禁止；オープン懸賞・クローズド懸賞別ルール
2. **第5条第1号（優良誤認表示）** — 商品・役務の品質・規格等について実際よりも著しく優良であると一般消費者に誤認させる表示の禁止
3. **第5条第2号（有利誤認表示）** — 価格その他の取引条件について実際よりも著しく有利であると一般消費者に誤認させる表示の禁止
4. **第5条第3号（指定告示行為）** — 内閣総理大臣指定の表示（例：商品の原産国に関する不当な表示告示、おとり広告告示等）
5. **第7条第2項（不実証広告規制、Substantiation Requirement）** — 消費者庁は表示の根拠資料の提出を求めることができ、提出されない場合は不当表示と推定される；2003年導入；強力な執行ツール
6. **第8条（課徴金）** — 不当表示の対象売上の3%；2014年導入；2024年改正で要件緩和；実際の措置事例で数千万円から数億円規模

### 2.3 Cyrenza利用への含意

Cyrenzaのレビューエージェント（`system-reviewer-marketing-brand`及び`system-reviewer-marketing-performance`）は、すべてのマーケティング・アウトプットを以下のJP Brand Supplement（M-J1..M-J5）及びJP Performance Supplement（P-J1..P-J5）に対してチェックする。

* **M-J1.** JARO自主規制及び業界倫理綱領適合性チェック
* **M-J2.** 景品表示法（景表法）優良誤認・有利誤認・指定告示適合性
* **M-J3.** 不正競争防止法（誤認惹起・信用毀損）適合性
* **M-J4.** APPI第27条第三者提供同意（個人情報を用いた直接マーケティング）
* **M-J5.** 日本語表現の文化的適切性（フランスのロワ・トゥーボン法のような法律はないが、文化的期待として）

* **P-J1.** APPI第27条個人情報を用いた直接マーケティングのオプトイン
* **P-J2.** 特定電子メール法のオプトイン；送信者情報表示義務；オプトアウトリンク必須
* **P-J3.** 特定商取引法第26条以下：通信販売・電話勧誘販売規制
* **P-J4.** 消費者庁・JFSA（金融庁）執行
* **P-J5.** JIAA（日本インタラクティブ広告協会）+ JAROデジタル広告基準

---

## 3. 消費者保護法 — 不当表示及び不公正な行為

### 3.1 景品表示法第5条 — 優良誤認・有利誤認

優良誤認（第5条第1号）の典型例：

* 「世界初」「業界No.1」「シェア1位」 — 客観的根拠（第三者調査）が必要；不実証広告規制で根拠資料提出義務
* 「100%自然由来」「無添加」 — 成分・製法の事実裏付けが必要
* 効果効能 — 試験結果・症例・査読論文等の科学的根拠が必要
* 比較広告 — 比較対象・比較条件の客観的明示が必要

有利誤認（第5条第2号）の典型例：

* 「期間限定50%OFF」 — 比較対象価格の事実性（二重価格表示告示）
* 「送料無料」 — 実質的な送料負担の有無
* 「初回購入者限定」 — 実際の対象者範囲
* サブスクリプション「いつでも解約可」 — 解約条件の事実適合性

### 3.2 指定告示行為

内閣総理大臣指定告示の代表例：

* **商品の原産国に関する不当な表示告示** — Made in Japan等の偽装
* **おとり広告告示** — 取引できない商品のおとり広告
* **無果汁の清涼飲料水等についての表示告示** — 100%、果汁等
* **ステルスマーケティング告示（2023年10月施行）** — 事業者の表示であるにもかかわらず一般消費者が事業者の表示であることを判別困難な表示の禁止；インフルエンサー広告に大きな影響

### 3.3 不実証広告規制（第7条第2項）

消費者庁は、優良誤認の疑いがある表示について、事業者に対して合理的な根拠資料の提出を15日以内に求めることができる。提出されない場合、不当表示と「推定」される（実質的に「みなされる」）。

* 提出資料は表示時点で保有していたものに限る
* 後付けで作成した資料は認められない
* 専門的・客観的・第三者性のある資料が望ましい

Cyrenzaのプロベナンス・マーカー（`[PROV:...]`、`[WEB:...]`、`[FACT:...]`）は、表示時点で根拠資料が存在することを示す監査証跡を提供する。レビューエージェントは未根拠の主張を`blocking`としてフラグする。

### 3.4 グリーンウォッシング — 強化される取締り

日本にはEU指令に対応する包括的グリーンウォッシング法はないが、以下の枠組みで強化されている。

* **景表法第5条** — 「環境にやさしい」「カーボンニュートラル」等の表示は実証義務の対象
* **環境表示ガイドライン（消費者庁、2024年改訂）** — 一般用語、ライフサイクル、認証マーク等のガイダンス
* **金融庁ESG投信監督指針** — 金融商品マーケティングにおけるグリーンウォッシング対策

Cyrenzaのレビューエージェントは未根拠の環境主張を`blocking`としてフラグする。

### 3.5 ステルスマーケティング告示（2023年10月）

2023年10月1日施行の指定告示。インフルエンサー・マーケティングに重大な影響：

* 事業者が広告であることを表示せずに自社商品・サービスを宣伝する行為が指定告示行為（不当表示）に該当
* 違反は措置命令・課徴金（対象売上3%）・公表対象
* 「PR」「広告」「タイアップ」「提供：[企業名]」等の明確な表示が必要
* ハッシュタグだけでは不十分（曖昧な「#sp」等は不可）

---

## 4. プライバシー及びCookie等のマーケティング遵守

### 4.1 個人情報保護法（APPI）の枠組み

APPIは2003年制定、2017年・2022年・2024年に大幅改正。マーケティング関連の主要規定：

* **第17条（取得時の利用目的特定）** — 利用目的をできる限り特定
* **第18条（利用目的による制限）** — 特定した利用目的の範囲内でのみ利用
* **第21条（取得時の通知公表）** — 利用目的の通知または公表
* **第27条（第三者提供制限）** — 原則として本人同意；オプトアウト方式は要件厳格化
* **第38条（保有個人データの開示等）** — 本人の権利
* **第28条（外国第三者への提供）** — 外国第三者提供は原則本人同意；当該国の個人情報保護制度の情報提供義務

### 4.2 Cookie等の取扱い

APPIは「個人情報」を識別性で定義するため、Cookie単体では原則として個人情報に該当しないが：

* **2022年4月改正** — 「個人関連情報」概念を導入（第26条の2）；Cookie・IP・位置情報等で、提供先で個人情報となるものは本人同意必要
* **電気通信事業法改正（2023年6月施行）** — 第27条の12：外部送信規律；ウェブサイト・アプリ運営者は利用者の端末から外部送信する情報について通知・公表・同意取得が必要
* **総務省「電気通信事業における個人情報保護ガイドライン（2022年6月）」** — Cookie・トラッキング情報の取扱い詳細

### 4.3 個人情報保護委員会（PPC）の執行プロファイル

* **2022年改正で罰則強化** — 法人の場合最大1億円；違反公表規定強化
* **2024年改正検討** — 損害賠償の集団訴訟制度導入検討中
* **直近事例** — LINEヤフー（2023-2024、行政指導）；JTBウェスト（顧客情報漏洩、改善命令）；NTTドコモ（2022、改善命令）

Cyrenzaのレビューエージェントは、Cookie同意・APPI第27条同意取得が不十分なマーケティング・プランを`blocking`としてフラグする。

### 4.4 Cyrenzaのマーケティング・データ・アーキテクチャ

* **ファーストパーティ・データ** — 推奨アーキテクチャ；APPI遵守の同意取得；保管時・通信時の暗号化
* **セカンドパーティ・データ** — APPI第27条共同利用・第三者提供の契約整備
* **サードパーティ・データ** — APPI第26条の2個人関連情報規律；提供元・取得経路の文書化

---

## 5. ダイレクトマーケティング規制

### 5.1 メールマーケティング — 特定電子メール法（2002年）

特定電子メール法は世界でも厳しいオプトイン規制：

* **第3条（オプトイン原則）** — 受信者の事前同意を得た場合に限り、特定電子メール（広告宣伝目的の電子メール）を送信可能
* **オプトインの例外** — 取引関係者；通知された連絡先；自己情報を表示している事業者・個人事業主
* **第4条（送信者情報表示義務）** — 送信者氏名・名称、住所、苦情・問合せ受付先（メール・URL・電話）の表示
* **第5条（受信拒否の通知）** — 「特定電子メールの送信に同意しない旨の通知方法」を明示；通知後は送信不可
* **記録保存義務** — 同意取得記録は保存が必要（実務では3年以上）
* **罰則** — 第34条：1年以下の懲役または100万円以下の罰金；法人は最大3,000万円

### 5.2 SMSマーケティング

SMSは特定電子メール法の対象外（電子メールの定義に含まれない場合がある）。ただし：

* **APPI第27条** — 個人情報（電話番号）を用いた第三者提供制限
* **改正電気通信事業法** — 外部送信規律
* **業界自主基準（JIAA等）** — 実務上のオプトイン徹底

### 5.3 電話勧誘販売 — 特定商取引法

特定商取引法第16条以下：

* **第16条** — 事業者の氏名等の明示義務
* **第17条** — 再勧誘の禁止；契約締結等の意思のないことを示した者に対する勧誘継続禁止
* **第18条** — 書面交付義務
* **第26条** — 通信販売規制
* **第34条** — 不当勧誘行為の禁止

DNCレジスタ相当の包括的制度はないが、業界自主基準で「断りリスト」管理が標準。

### 5.4 郵送マーケティング — APPI

APPI第18条利用目的の範囲内。特別な統制制度なし。日本ダイレクトメール協会の「DM配信停止サービス」が実務上の標準。

### 5.5 Cyrenzaのコンプライアンス

Cyrenzaは以下を備えたダイレクトマーケティング・プランを生成：

* メール／SMSテンプレートにおけるオプトイン要件の明示
* 送信者情報表示（特電法第4条要件）
* 受信拒否通知方法の明示（特電法第5条要件）
* 同意取得記録の保存要件のシグナリング
* レビューエージェントは、オプトイン同意取得メカニズムが欠落するプランを`blocking`としてフラグ

---

## 6. インフルエンサー及び推薦・タイアップの表示

### 6.1 法的枠組み

日本のインフルエンサー・マーケティングは、複数規制の重畳適用：

* **景表法第5条 + ステルスマーケティング告示（2023年10月）** — 事業者表示の判別困難な表示は不当表示
* **不正競争防止法第2条第1項第14号** — 信用毀損行為（競争関係下での虚偽事実告知）
* **APPI** — インフルエンサー・キャンペーンにおける個人情報処理
* **AI事業者ガイドライン** — 合成・AI生成インフルエンサーコンテンツへの透明性期待

### 6.2 表示基準

ステルスマーケティング告示2023年10月施行以降、以下が標準：

* **明示的表示** — 「PR」「広告」「タイアップ」「[企業名]提供」「Sponsored by [企業名]」
* **配置** — 投稿の冒頭または視認しやすい位置；ハッシュタグの中に埋もれさせない
* **対価の有無** — 金銭・物品・無償提供すべて表示対象
* **アフィリエイトリンク** — 表示必須
* **プラットフォーム機能** — Instagram「タイアップ投稿」、TikTok「Branded Content」等の活用推奨

### 6.3 Cyrenzaのインフルエンサー・テンプレート

Cyrenzaのインフルエンサー・ブリーフ・テンプレートには以下がデフォルト：

* 「PR」または「広告」表示要件
* 表示位置ルール（冒頭、ハッシュタグクラウドではない）
* プラットフォーム別ツール（Instagramタイアップ投稿等）
* 公開前のマーケティング担当者サインオフ
* 監査ログ（ブリーフ＋インフルエンサー契約）

---

## 7. 業界別広告規制

### 7.1 医薬品・医療機器（薬機法）

* **薬機法第66条（誇大広告等の禁止）** — 効能・効果、性能等についての誇大表示の禁止
* **薬機法第68条（未承認医薬品等の広告禁止）** — 承認・認証前の広告全面禁止
* **医薬品等適正広告基準（厚労省告示）** — 詳細運用基準
* **医療広告ガイドライン（厚労省、2018年）** — 医療機関広告のルール

Cyrenzaのレビューエージェントは、薬機法関連表示を`major`としてフラグ（外部弁護士による評価が必要）。

### 7.2 健康食品 — 健康増進法第65条

* **健康増進法第65条** — 食品の効能効果等についての虚偽誇大表示の禁止；消費者庁所管
* **景表法** — 重畳適用
* **特保（特定保健用食品）・機能性表示食品** — 個別申請＋表示審査制度
* **トクホ・機能性表示食品ガイドライン** — 詳細運用

### 7.3 アルコール — 業界自主規制

* 包括的な広告規制法令なし
* **酒類業組合等に関する法律** — 商慣行規制
* **業界自主基準** — ビール酒造組合・日本洋酒酒造組合等の自主規制
* **未成年者飲酒防止** — 包装・広告に「20歳未満の者の飲酒は法律で禁じられています」表示
* **TV・ラジオ放送基準** — 民放連自主基準で時間帯規制等

### 7.4 たばこ — JT自主規制 + 業界規制

* **たばこ事業法** — 直接的広告規制は限定的
* **未成年者喫煙防止法** + **健康増進法第25条受動喫煙防止**
* **業界自主基準** — 全国たばこ販売協同組合連合会等
* **TV広告全面禁止** — 民放連自主基準
* **加熱式たばこ・電子たばこ** — 同等規制

Cyrenzaは日本市場向けたばこマーケティング・コンテンツの作成を支援しない。

### 7.5 金融商品

* **金融商品取引法** — 第37条広告等規制；リスク情報・誤解防止表示
* **金融商品の販売等に関する法律** — 重要事項説明
* **保険業法** — 保険商品マーケティング規制
* **暗号資産（仮想通貨）規制** — 資金決済法・金商法規制；リスク警告必須

詳細は日本金融コンプライアンス・パックを参照。

### 7.6 ギャンブル

* **公営競技** — 競馬法・自転車競技法・モーターボート競走法・小型自動車競走法；広告規制あり
* **宝くじ** — 当せん金付証票法
* **パチンコ** — 風営法第23条；広告規制
* **オンラインカジノ** — 違法

---

## 8. マーケティングAIガバナンス

### 8.1 AI事業者ガイドライン（経済産業省・総務省、2024年4月）

日本のAIガバナンスは現在任意ベース：

* **AI戦略2022→AI事業者ガイドライン（2024年4月）** — 経産省・総務省共同；事業者向けの10原則
* **広島AIプロセス（2023年G7議長国）** — 高度AIシステムの国際指針；日本がリード
* **個人情報保護委員会「生成AIサービスの利用に関する注意喚起等」（2023年6月）** — APPI下の生成AI利用ガイダンス
* **法律化タイムライン** — 2025-2026年の法制化議論進行中

### 8.2 プログラマティック及びクリエイティブAIへの含意

* **AI生成コンテンツ** — AI事業者ガイドラインは透明性・出典明示を推奨；Cyrenzaはメタデータ＋可視ラベルで実装
* **AIパーソナライズド広告** — プログラマティック・ターゲティングはAPPI第27条＋AI事業者ガイドライン高リスク評価対象
* **合成インフルエンサー（CGI／ディープフェイク）** — ステルスマーケティング告示＋AI事業者ガイドラインで透明性強化要請
* **ディープフェイク** — 名誉毀損・著作権法・個人情報保護法・著作隣接権等が重畳適用

### 8.3 AI事業者ガイドライン10原則の主な該当項目

* **人間中心** — 人間の自律的意思決定の尊重
* **公平性** — バイアス回避
* **プライバシー保護** — APPI整合
* **透明性** — AI出力の表示
* **アカウンタビリティ** — 責任体制構築
* **適切な情報セキュリティ** — 情報セキュリティ確保

### 8.4 PPCの生成AI関連注意喚起

PPCは2023年6月に生成AIサービス利用に関する注意喚起を公表：

* 個人情報を含むプロンプト入力は第三者提供（APPI第27条）に該当しうる
* 生成AIサービス事業者が国外にある場合、APPI第28条外国第三者提供の規律が及ぶ
* 学習データへの個人情報利用は事前同意・オプトアウト機会が必要

Cyrenzaは、テナントデータがファウンデーション・モデル提供者の学習に使用されないことを契約上保証する。

---

## 9. データ・レジデンシー及びホスティング

### 9.1 日本マーケティング・クライアント向け利用可能リージョン

* **東京** — `ap-northeast-1`（日本テナントのデフォルト；APPI整合・国内）
* **大阪** — `ap-northeast-3`（オプション、ディザスタリカバリ）
* **東京＋大阪マルチリージョン** — 高可用性オプション

### 9.2 国外データ移転

APPI第28条「外国にある第三者への提供」の規律：

* **本人同意** — 当該外国の個人情報保護制度・第三者の措置の情報提供必須
* **基準適合体制** — 当該国の体制が日本と同等水準（OECD加盟国等）
* **個人情報保護委員会指定外国** — EU・英国は「同等水準」指定済み；米国は未指定（個別評価）
* **テナントオプトイン `cross_border_inference_consent`** — 国際モデル提供者でのAI推論（特に米LLM提供者）；契約条項＋移転影響評価

### 9.3 マーケティング・トラッキング・データの高度な機微性

マーケティング・トラッキング・データは典型的に：

* IPアドレス（PPC：他のデータと結合した場合に個人情報）
* デバイスID／Cookie ID（個人関連情報＋外部送信規律対象）
* 閲覧履歴／クリックパス
* ユーザID紐付けコンバージョン・データ
* CRMデータ

Cyrenzaのマーケティング・アーキテクチャは：

* APPI整合の保管場所（東京デフォルト）
* 仮名化（可能な範囲で）
* 取得経路の文書化
* 自動保存期間（トラッキングは90日デフォルト；テナント別設定可）

---

## 10. 認証及び監査

* **SOC 2 Type II** — 年次監査；報告書はNDA下で利用可
* **ISO 27001:2022** — 維持
* **ISO 27018:2019** — 維持（クラウド個人情報保護）
* **PrivacyMark（プライバシーマーク）** — 取得検討中（JIPDEC認定）；2026年Q4目標
* **ISMAP（政府情報システムのためのセキュリティ評価制度）** — 取得検討中；政府機関クライアント対応
* **APEC CBPR** — モニタリング；2026-2027年取得目標

---

## 11. 契約条項

日本マーケティング・クライアント向けマスター・サービス契約（MSA）：

1. **APPI第26条／第27条委託契約**
   * Cyrenzaは「個人データの取扱いの委託先」
   * 再委託先（LLM提供者）は承認＋文書化
   * APPI第28条外国第三者提供の同意要件の遵守
   * 年次監査権（委託元）
2. **特電法・APPI Cookie同意条項** — 設定はクライアントの責任；Cyrenzaはテンプレート提供
3. **景表法インデムニティ** — クライアントが広告内容について責任；Cyrenzaの責任はプラットフォーム障害に限定
4. **AIガバナンス分担** — CyrenzaはGPAIインテグレーター；クライアントはデプロイヤー；AI事業者ガイドラインに従い分担
5. **賠償責任上限** — 12ヶ月分の利用料；APPI違反・秘密保持義務違反は無制限
6. **解約・データ・ポータビリティ・引継** — APPI＋市場慣行に従う
7. **保険** — 専門賠償責任保険＋サイバー保険＋データ漏洩保険（市場相応の限度額）

---

## 12. 外部弁護士向け検証チェックリスト

| # | 検証項目 | ステータス |
|---|---|---|
| 1 | 景表法（不当表示・課徴金）規定及び消費者庁措置事例の正確性 | 要検証 |
| 2 | ステルスマーケティング告示（2023年10月）の反映 | 要検証 |
| 3 | 不実証広告規制（第7条第2項）の適用範囲 | 要検証 |
| 4 | APPI第27条第三者提供制限及びCookie・個人関連情報規律 | 要検証 |
| 5 | 改正電気通信事業法第27条の12外部送信規律の反映 | 要検証 |
| 6 | 特定電子メール法のオプトイン要件＋送信者情報表示義務 | 要検証 |
| 7 | 特定商取引法の電話勧誘販売規制 | 要検証 |
| 8 | 薬機法第66条・第68条 + 医薬品等適正広告基準の正確性 | 要検証 |
| 9 | AI事業者ガイドライン（2024年4月）整合性 | 要検証 |
| 10 | 環境表示ガイドライン（消費者庁2024年改訂）整合性 | 要検証 |
| 11 | 業界別規制（アルコール・たばこ・金融・ギャンブル）カバレッジ | 要検証 |
| 12 | MSA契約条項（賠償上限・保険・インデムニティ） | 要検証 |
| 13 | APPI第28条外国第三者提供保護（マーケティング・トラッキング・データ） | 要検証 |
| 14 | リバーシビリティ手続（90日トラッキング削除） | 要検証 |
| 15 | プロファイリング向けPIA／DPIA相当テンプレート | 要検証 |

---

## 13. 附属書

### 附属書A — 用語集

* **JARO** — 日本広告審査機構
* **景表法** — 不当景品類及び不当表示防止法
* **不競法** — 不正競争防止法
* **特商法** — 特定商取引に関する法律
* **APPI** — 個人情報の保護に関する法律
* **PPC** — 個人情報保護委員会
* **特電法** — 特定電子メールの送信の適正化等に関する法律
* **薬機法** — 医薬品、医療機器等の品質、有効性及び安全性の確保等に関する法律
* **ステマ告示** — ステルスマーケティング告示（2023年10月）
* **JAA** — 日本広告主協会
* **JAAA** — 日本広告業協会
* **JIAA** — 日本インタラクティブ広告協会
* **DPO** — Data Protection Officer
* **PIA** — Privacy Impact Assessment
* **ISMAP** — 政府情報システムのためのセキュリティ評価制度
* **CBPR** — APEC Cross-Border Privacy Rules

### 附属書B — 連絡先

* **CyrenzaのDPO** — 委託契約（DPA）にて通知
* **Cyrenzaセキュリティチーム** — マスター契約（MSA）にて通知
* **インシデント対応（セキュリティ・インシデント）** — 24/7ホットラインをDPAにて通知

---

**ステータス:** ドラフト — 日本の弁護士による外部検証待ち。検証チェックリスト（15項目）はセクション12参照。

**日付:** 2026年5月

---

## 14. English Summary

This document is the Japan Marketing compliance narrative for
Cyrenza, the AI platform serving Japanese marketing agencies (brand,
performance, PR, content, influencer, SEO, lifecycle) and in-house
marketing teams.

**Frameworks addressed:**

1. **Advertising self-regulation + Premiums and Representations Act
   (Keihinhyouji-hou — 景表法)** — JARO industry self-regulation;
   Premiums and Representations Act Article 5 (优良误认 / yuuryou-gonin
   misrepresentation, 有利誤認 / yuuri-gonin advantageous-condition
   misrepresentation, designated-notice acts); substantiation
   requirement under Article 7(2); 3% of relevant turnover penalty
   under Article 8; Consumer Affairs Agency enforcement.
2. **Stealth Marketing Notice (October 2023)** — designated notice
   act under Article 5(3); influencer content where consumers cannot
   identify the post as advertising is per-se unfair; "PR", "広告",
   "Sponsored by [brand]", or platform tools required at the start
   of the post (not buried in hashtag clouds).
3. **Unfair Competition Prevention Act (Fusei-Kyousou-Boushi-hou)**
   — Article 2(1)(13) misleading representations; Article 2(1)(14)
   defamatory statements about competitors; Article 2(1)(20) quality
   misrepresentation.
4. **Privacy + cookie compliance — APPI** — Article 27 third-party
   transfer (default opt-in for personal-data direct marketing);
   2022 amendments on personal-related information (kojin-kanren-
   jouhou) covering cookies / device IDs that become personal data
   on transfer; Telecommunications Business Act Article 27-12 (June
   2023) external transmission rules covering websites and apps;
   PPC enforcement.
5. **Direct marketing — Anti-Spam Law (Tokuteideenshi-Mail-hou)**
   — opt-in for commercial email; sender ID + opt-out link required;
   record-retention requirements; up to JPY 30M corporate fine.
6. **Telemarketing — Specified Commercial Transactions Act
   (Tokutei-Shougyo-Torihiki-hou)** — Article 16 trader identification;
   Article 17 prohibition of repeat solicitation; Article 18 written
   document delivery; no comprehensive DNC register but industry
   "do-not-call" lists are standard.
7. **Influencer + endorsement disclosure** — Stealth Marketing Notice
   (Oct 2023) requires "PR" / "広告" / sponsorship indicator;
   ASAI-style hashtag-only disclosure insufficient.
8. **Sectoral restrictions** — Pharmaceutical and Medical Device Act
   (薬機法) Articles 66 + 68 (no false / exaggerated claims; no
   pre-approval ads); Health Promotion Act Article 65 (food efficacy
   claims); alcohol via industry self-reg + minor-protection law;
   tobacco bans via industry standard + Health Promotion Act 25;
   gambling tightly restricted; financial services FIEA Article 37.
9. **AI governance** — AI Business Operator Guidelines (April 2024,
   METI / MIC); voluntary 10 principles; Hiroshima AI Process (G7);
   PPC guidance on generative AI (June 2023); legislation tracking
   2025-2026.
10. **Certifications** — SOC 2 Type II; ISO 27001:2022; ISO
    27018:2019; PrivacyMark (JIPDEC) target Q4 2026; ISMAP target
    for government clients; APEC CBPR 2026-2027 target.

**Japan-specific notes:**

* **APPI Article 27** is among the most stringent personal-data
  consent regimes in OECD — opt-in default for personal-data direct
  marketing in many sectors.
* **Telecommunications Business Act Article 27-12 (June 2023)** is
  the major recent change — websites and apps must notify / publish /
  obtain consent for external transmission of user-device information
  (cookies, device IDs). This goes beyond APPI's identifiability
  test and aligns with EU ePrivacy in some respects.
* **Substantiation requirement under Premiums and Representations
  Act Article 7(2)** is one of the strongest "burden-shifting" tools
  globally — Consumer Affairs Agency can require evidence within 15
  days; failure to provide creates a presumption of unfair
  representation.
* **Stealth Marketing Notice (Oct 2023)** is a recent and high-
  profile addition that has materially shifted influencer-marketing
  practice in Japan.
* **JARO**'s self-regulation has industry weight similar to ASA in
  the UK, but no statutory standing; Consumer Affairs Agency holds
  the binding-enforcement power.
* **Tokyo (`ap-northeast-1`)** is default region for Japan tenants;
  cross-border to US blocked by default; APPI Article 28 opt-in
  required.

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption.
* APPI-aligned Data Processing Addendum standard; APPI Article 28
  safeguards for any cross-border.
* Default hosting in `ap-northeast-1` (Tokyo); Japan-only by default.
* Foundation model providers contractually prohibited from using
  tenant data for training (PPC June 2023 guidance).
* Marketing-specific reviewers (`system-reviewer-marketing-brand` +
  `system-reviewer-marketing-performance`) apply the JP supplements
  (M-J1..M-J5 + P-J1..P-J5) on every artifact.

**Contractual representations:**

* APPI Articles 26 / 27 entrustment-contract standard.
* Hosting commitment in chosen region; no transfer outside Japan
  without explicit opt-in (APPI Article 28 satisfied).
* No reuse of tenant data for training (foundation models OR Cyrenza).
* Premiums and Representations Act / Pharmaceutical and Medical
  Device Act indemnification — client retains responsibility for
  ad output substance; Cyrenza liable for platform faults.
* AI Business Operator Guidelines provider / deployer split — Cyrenza
  as model integrator; client as deployer.
* Annual right-to-audit; ad-hoc on incident.
* Reversibility — 30 days post-termination.
* Liability: capped at 12 months of fees; uncapped for APPI
  violations + breach of confidentiality.

**Status:** DRAFT — outside Japanese counsel review pending.
Verification checklist (15 items) provided in section 12.

**Date:** May 2026
