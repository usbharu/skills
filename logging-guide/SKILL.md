---
name: logging-guide
description: コードにロギングを追加・設計するためのガイドスキル。既存コードへのログ追加、新規コード作成時のロギング設計の両方に対応する。「ログを追加して」「ロギングを入れて」「デバッグしやすくして」「トレーサビリティを改善して」「ログレベルを見直して」といったリクエストや、新規コード作成時にロギングが必要になりそうな場面で積極的に使うこと。対象言語はJava、Kotlin、TypeScript/JavaScript。
---

# Logging Guide

コードにロギングを追加・設計する際のガイドライン。ログは本番環境での障害調査、パフォーマンス分析、ビジネスフロー追跡の生命線であり、適切に設計されたログは問題の発見・解決時間を劇的に短縮する。

## ログレベルの使い分け

各レベルには明確な目的がある。「なぜこのレベルなのか」を理解して使い分けることが重要。

### TRACE - メソッドの入口と出口

**目的**: 処理の流れを細かく追跡する。本番では通常無効だが、問題発生時にオンにすると「どのメソッドまで到達したか」「どこで止まったか」がすぐ分かる。

**対象**: 副作用のあるpublicメソッドの開始と終了。副作用とは、DBへの書き込み、ファイル操作、外部API呼び出し、状態の変更など、呼び出し元の外部に影響を与える操作のこと。純粋な計算やgetterのような参照だけのメソッドにはtraceは不要。

**INFOとの使い分け**: 同じメソッドがビジネスイベントの境界でもある場合、開始/完了はINFOで記録する。この場合、TRACEで同じ情報を重ねる必要はない。TRACEは、INFOを出さない内部ステップ（分岐、リトライ、補助メソッド）の追跡に使う。判断に迷ったら「運用チームが本番で読むならINFO、開発者が一時的に追うならTRACE」で考える。

**高頻度ループ内のTRACE**: 1入力アイテムにつき1本のTRACE（DEBUG/TRACE合計で1本まで）に集約し、そのアイテムが呼ぶメソッドの入口/出口TRACEは省略する。TRACEの目的は処理の流れの追跡であり、同じアイテムの開始/終了を多重に出すとログ量だけが増える。ループ内のTRACEは「どのアイテムを処理中か」が分かる1本に絞る。

**書き方のポイント**:
- 開始ログにはメソッド名と主要な引数を含める（ただし機密情報は除く）
- 終了ログには処理結果の概要を含める（成功/失敗、処理件数など）
- 引数や戻り値をそのまま出すのではなく、識別に必要な最小限の情報にとどめる

**Java/Kotlin の例:**
```java
public void updateUserProfile(long userId, UserProfileRequest request) {
    log.trace("updateUserProfile started: userId={}", userId);
    // ... 処理 ...
    log.trace("updateUserProfile completed: userId={}", userId);
}
```

```kotlin
fun updateUserProfile(userId: Long, request: UserProfileRequest) {
    log.trace { "updateUserProfile started: userId=$userId" }
    // ... 処理 ...
    log.trace { "updateUserProfile completed: userId=$userId" }
}
```

**TypeScript の例（pinoなどtraceレベルを持つロガー向け）:**
```typescript
async updateUserProfile(userId: number, request: UserProfileRequest): Promise<void> {
    this.logger.trace(`updateUserProfile started: userId=${userId}`);
    // ... 処理 ...
    this.logger.trace(`updateUserProfile completed: userId=${userId}`);
}
```

NestJS の `Logger` を直接使う場合、TRACE は `verbose`、INFO は `log` に読み替える。`warn(message, error)` は第2引数をスタックトレースとして扱わないため、スタックを残すなら `error(message, error.stack)` を使う。5レベルを同じ名前に揃えたい場合は、pino/winstonを使うか、薄いアダプタを挟む（詳細は「言語別のロガー設定の推奨」を参照）。

### DEBUG - 再現性のない箇所

**目的**: 開発・デバッグ時に、外部要因で結果が変わる箇所の実際の値を記録する。「同じ入力でも毎回同じ結果にならない箇所」を重点的にログする。こうした箇所はバグの再現が難しいため、ログが唯一の手がかりになることが多い。

**対象**:
- 外部APIのリクエスト/レスポンス
- データベースクエリの結果（件数や主要な値）
- 設定値の読み込み結果
- キャッシュのヒット/ミス
- 乱数・タイムスタンプに依存する処理
- 環境変数や外部設定に依存する分岐

**書き方のポイント**:
- 何が起きたか（事実）と、それに関する具体的な値を記録する
- レスポンス全体をダンプするのではなく、デバッグに必要な要点を記録する

**例:**
```java
UserEntity user = userRepository.findById(userId).orElse(null);
log.debug("User lookup result: userId={}, found={}", userId, user != null);

HttpResponse response = httpClient.send(request);
log.debug("External API responded: endpoint={}, status={}, latencyMs={}",
    endpoint, response.statusCode(), latencyMs);
```

```kotlin
val user = userRepository.findById(userId)
log.debug { "User lookup result: userId=$userId, found=${user != null}" }
```

```typescript
const user = await this.userRepository.findById(userId);
this.logger.debug(`User lookup result: userId=${userId}, found=${user != null}`);
```

### INFO - ビジネスロジックの開始と終了

**目的**: ビジネス上重要な処理の開始・完了・結果を記録する。本番環境で常に有効にするレベルなので、運用チームが「今システムで何が起きているか」を把握できる粒度にする。

**対象**:
- 注文処理、決済処理、ユーザー登録など、ビジネス上意味のある一連の処理
- バッチ処理やスケジュールジョブの開始・終了
- 重要な状態遷移（ステータス変更など）

**書き方のポイント**:
- ビジネス的な文脈で何が起きたかが分かるメッセージにする
- 技術的な詳細よりも「何の処理が、どの対象に、どうなったか」を優先する
- 開始ログと終了ログをペアにして、処理時間の計測にも使えるようにする

**例:**
```java
public OrderResult processOrder(OrderRequest orderRequest) {
    log.info("Order processing started: orderId={}, customerId={}, itemCount={}",
        orderRequest.getOrderId(), orderRequest.getCustomerId(), orderRequest.getItems().size());

    // ... ビジネスロジック ...

    log.info("Order processing completed: orderId={}, status={}, totalAmount={}",
        orderRequest.getOrderId(), result.getStatus(), result.getTotalAmount());
    return result;
}
```

### WARN - 例外をcatchした時

**目的**: 想定内だが注意が必要な状況を記録する。処理は継続するが、頻発すれば調査が必要になるケースを捕捉する。

**原則**: 例外をcatchしてその層で処理する場合、基本的にWARNレベルでログを出す。例外はそもそも「異常な状態」を表すものなので、たとえリカバリ可能であっても記録に残す価値がある。ただし、再スローのみを行う層はログを出さない（「二重ログの回避」を参照）。

**ただし例外がある場合:**
- ビジネス上想定済みの例外（例: 「該当データなし」で正常フローとして処理する場合）は、DEBUGに下げてもよい。ここでいう「ビジネス上想定済み」は、正常な業務結果として扱う場合を指す。フローが継続するからといって、メール送信失敗などの技術的I/O失敗をDEBUGに下げない
- リトライで成功が見込める一時的なエラーは、リトライ中の試行結果をDEBUGまたはTRACEのどちらかに統一する（DEBUGは本番で無効にする）。最終結果は1本だけにし、成功ならDEBUG、最終失敗ならWARNまたはERROR。試行ログと最終結果ログは役割が違い、二重ログには数えない。1アイテムにつきDEBUG/TRACEを合計1本までとする場合は、試行ログを省略し、試行回数を最終結果に含める
- 復旧不能な致命的エラーはERRORを使う

**二重ログの回避（例外の所有層）:** 同じ例外をログに出すのは1層だけにする。どの層が所有するかは、次の3つから設計時に決める。

- **I/O境界で所有する**: 外部APIやDBの呼び出しを包む層で、操作名・識別子・latencyを添えてWARNを1回出す。上位層は再スローするだけでログを出さない。文脈が最も濃いのはこの層なので、障害調査では第一候補になる。
- **最終処理層で所有する**: 例外をcatchして処理を継続/終了する層（リクエストハンドラ、ジョブ境界など）で1回だけログする。I/O境界は再スローのみでログを出さない。複数のI/O失敗をまとめて1件のエラーとして扱いたい場合に向く。
- **例外を戻り値に変換して所有する**: 呼び出し元が不明で、例外を再スローすると二重ログの恐れがある場合は、I/O境界で例外を結果オブジェクト（失敗理由付き）に変換し、そこで1回ログして呼び出し元には結果を返す。ロールバックやリトライの責務が変わるため、トレードオフを設計メモに残す。

どれを選んでもよいが、同じ例外を両方の層でログしてはいけない。再スローのみの層はログを出さない（ここで禁止するのは例外オブジェクト/スタックの出力。件数・statusなどの結果メトリクスのDEBUGは別）。完了サマリ（件数・status）と失敗詳細（WARN/ERROR）は別イベントであり、二重ログには数えない。同じ失敗の詳細を2回出さないことがルール。

**どちらを選ぶかの既定:** 呼び出し元を確認できて「再スロー専用」と分かる場合は、I/O境界で所有してよい。呼び出し元を確認できない場合は、安全側に倒してI/O境界ではログを出さず、最終層に任せる（前提をコメントやレビュー結果に残す）。I/O境界と再スロー境界が同じクラスの場合は、どちらか一方に決め、クラスのコメントで「この例外はここでログし、呼び出し元は再スローのみ」と宣言する。

**スコープごとの所有層:** 例外の所有層はスコープごとに1つ決める。行単位の失敗とジョブ全体の失敗のように、処理を継続する範囲が異なる場合は、それぞれに最終処理層を置いてよい（例: 行のWARNは行ループ、ジョブのERRORはジョブ境界）。「1箇所」とは「全システムで1クラス」ではなく「同じ例外インスタンスを1層だけがログする」という意味。

**最終層が見えない場合:** 単一クラスのレビューで呼び出し元が分からない場合は、そのクラスが再スローするならログを出さず、「例外ログは呼び出し元の最終処理層が担当する」と前提をコメントやレビュー結果に残す。呼び出し元がログを出さない構成なら、そのクラスで1回だけ出す。

**所有層の書き方:** 所有層は具体的なクラス名が分からなければ、役割名（Controller、ExceptionFilter、ジョブ境界など）でよい。前提と、実装時に確認する条件（呼び出し元がログを出さないならこの層で出す、など）をコメントやレビュー結果に残す。単一ファイルの成果物では、委譲先のログ本体が同じファイルになくても、所有層の宣言（役割名・再スロー専用・確認条件）をもって成果物の所有層要件を満たすとみなす。

**外部I/Oの失敗:** I/O境界で例外を所有する場合、外部APIやDBの呼び出し結果は、成功時はDEBUG、失敗時はWARNで記録する。同じ例外のスタックをDEBUGとWARNの両方に出さない。WARNには例外オブジェクトに加えて、status、reason、latencyなど結果を判断できる項目を含める。件数・status・latencyなどの結果メトリクスは例外スタックとは別物であり、成功・失敗の両方でDEBUGに記録してよい（WARNと重複する情報はWARN側に寄せる）。I/O境界で所有する場合は、このWARNがその例外の唯一のログになる。成功の結果DEBUGと最終失敗のWARNは、同じ層に置く必要はない。最終層所有モデルでは、成功DEBUGをI/Oアダプタ、最終失敗WARNを行ループやジョブ境界に置いてよい。所有層のルールが縛るのは例外スタックであり、結果ログはイベント単位で配置を決める。

例外を投げずに失敗を返すAPI（Resultオブジェクト、`success=false`、エラーコード付きレスポンスなど）も、失敗を表す戻り値なら同じルールで扱う。成功時のDEBUGは出さず、WARNに結果項目を含めて1回だけ記録する。戻り値が成功/失敗のbooleanだけで、業務判定か技術失敗かを区別できない場合は、業務NGと決めつけず技術失敗として扱う（安全側）。業務NGとして扱うには、API仕様で明示された判定（`valid=false`、拒否理由コードなど）を根拠にする。区別が必要なら、アダプタで「技術的成否」と「業務判定」を別フィールドに分ける。ただし、API契約や要件が特定の結果を業務判定と明示している場合は、それを優先し、前提をコメントや設計メモに残す。

**業務上の却下と技術的失敗:** 外部呼び出しが技術的に成功しても、業務判定がNG（検証NG、入力不正など）の場合は、技術的失敗とは分けて扱う。業務NGをWARNにすると正常な業務結果が警告で埋もれるため、件数は集約ログ（INFO/DEBUG）で把握し、理由は業務データ側（DBのエラー理由など）に記録する。WARN/ERRORは、API障害やDB障害など処理を継続できない技術的失敗に使う。既定は「業務NGをWARNにしない」。WARNにする場合は、運用上の理由と、技術的失敗と区別できるアラート経路を設計メモに明記する。業務NGをDEBUGに下げる場合は、本番で見える代替チャネル（DBの理由記録、集約件数、メトリクス）を必ず用意する。ログに残らないからといって、業務NGの追跡手段を失ってはいけない。単発でユーザーに見える業務結果（決済拒否・注文失敗など）はINFOを既定にし、DEBUGは集約・診断用の詳細に使う。

例: 与信NG・残高不足・検証NGは業務NG。タイムアウト・5xx・接続エラーは技術的失敗。同じ外部APIでも、返ってきた結果が業務判定なら業務NG、呼び出し自体が完了しなければ技術的失敗として扱う。HTTP 4xxは、API仕様が業務NGと定義している場合を除き、技術的失敗（契約違反・設定不備）として扱う。明示的な業務判定（2xx + `valid=false` など）だけを業務NGの既定にする。

**書き方のポイント**:
- 例外オブジェクト自体をログに渡してスタックトレースを残す
- 何をしようとして失敗したかの文脈を添える
- 可能なら、リカバリのために何をしたかも記録する

**例:**
```java
try {
    notificationService.sendEmail(userId, emailContent);
} catch (EmailDeliveryException e) {
    log.warn("Failed to send email notification: userId={}, will retry later", userId, e);
    retryQueue.enqueue(new EmailRetryTask(userId, emailContent));
}
```

```kotlin
try {
    notificationService.sendEmail(userId, emailContent)
} catch (e: EmailDeliveryException) {
    log.warn(e) { "Failed to send email notification: userId=$userId, will retry later" }
    retryQueue.enqueue(EmailRetryTask(userId, emailContent))
}
```

```typescript
// アプリ内のロガー抽象（warn(message, error) を定義したもの）向け。
// pino は logger.warn({ err: error }, message)、
// NestJS Logger は error(message, error.stack) を使う。
try {
    await this.notificationService.sendEmail(userId, emailContent);
} catch (error) {
    this.logger.warn(`Failed to send email notification: userId=${userId}, will retry later`, error);
    await this.retryQueue.enqueue(new EmailRetryTask(userId, emailContent));
}
```

### ERROR - 復旧不能な致命的エラー

WARNとの違い: ERRORは「この処理は失敗し、自動的な復旧もできない」場合に使う。運用チームへのアラートにつながるレベルという意識を持つ。

## 機密情報の保護

ログに機密情報を出力してはいけない。ログファイルは広範囲のエンジニアがアクセスでき、ログ集約サービスに転送されることも多い。機密情報がログに含まれると、情報漏洩のリスクになる。

**ログに含めてはいけない情報:**
- パスワード、トークン、APIキー、シークレット
- クレジットカード番号、銀行口座情報
- マイナンバー、社会保障番号などの個人識別番号
- メールアドレス、電話番号、住所（必要な場合はマスクする）
- セッションID、認証トークンの完全な値

**マスクの方法:**
- IDの末尾数桁だけを表示: `cardNumber=****1234`
- 存在するかどうかだけを示す: `apiKey=[PRESENT]`
- ハッシュ値を使う: `email=sha256:a1b2c3...`

**引数をログに出す際の確認手順:**
1. その値は機密情報に該当しないか？
2. その値がログに残って問題ないか？
3. 本当にデバッグに必要か？IDだけで十分ではないか？

**例:**
```java
// NG: パスワードがログに含まれる
log.debug("Login attempt: username={}, password={}", username, password);

// OK: パスワードは出さず、試行の事実だけ記録
log.debug("Login attempt: username={}", username);

// NG: トークン全体がログに含まれる
log.debug("API call with token: {}", authToken);

// OK: トークンの存在だけ記録
log.debug("API call: tokenPresent={}", authToken != null);
```

## ログの出力元の追跡可能性

ログを見たときに「どのクラス（モジュール）のどの処理から出たログなのか」が即座に分かることが重要。大規模システムでは同じようなメッセージが複数箇所から出ることがあり、出力元が分からないと調査が困難になる。

**言語別のロガー設定:**

**Java (SLF4J/Logback):**
```java
// クラスごとにロガーを取得する。ロガー名にクラスのFQCNが使われるため、
// ログ出力時に自動的にどのクラスから出たかが分かる。
private static final Logger log = LoggerFactory.getLogger(OrderService.class);
```

**Kotlin (kotlin-logging / SLF4J):**
```kotlin
// companion object で宣言するか、トップレベル関数で取得する
companion object {
    private val log = LoggerFactory.getLogger(OrderService::class.java)
}

// または kotlin-logging を使う場合
private val log = KotlinLogging.logger {}
```

**TypeScript (クラスベースのロガー):**
```typescript
// NestJSの場合
private readonly logger = new Logger(OrderService.name);

// winston等の場合、child loggerでコンテキストを付与する
private readonly logger = parentLogger.child({ service: 'OrderService' });
```

**追加のコンテキスト情報:**
リクエストIDやトランザクションIDなど、横断的な追跡情報がある場合はMDC（Mapped Diagnostic Context）やAsyncLocalStorageを活用する。

```java
// Java: MDCにリクエストIDを設定（フィルタやインターセプタで）
MDC.put("requestId", requestId);
// ログ出力時に自動的にrequestIdが含まれる（logback.xmlで設定）
```

```typescript
// TypeScript: AsyncLocalStorageでリクエストコンテキストを伝播
const store = new AsyncLocalStorage<{ requestId: string }>();
```

## ループ内のログ出力

ループ内でログを出すと、反復回数に比例してログ量が爆発する。1000件のデータを処理するループで毎回INFOログを出すと1000行のログが生成され、ログファイルの肥大化、パフォーマンス劣化、他の重要なログの埋没を引き起こす。

**集約ルールの適用範囲:** 集約が必要なのはINFO/WARN/ERROR（本番で常時有効なレベル）。DEBUG/TRACEは本番で無効にすることを条件に、1入力アイテムにつき、DEBUG/TRACEを合計1本までならループ内で出してよい。外部I/Oの結果DEBUGはこの例外に該当する。

**対策パターン:**

### 1. 集約ログ: ループの前後にだけログを出す
```java
log.info("Batch processing started: totalItems={}", items.size());
int successCount = 0;
int failureCount = 0;
for (Item item : items) {
    try {
        process(item);
        successCount++;
    } catch (Exception e) {
        failureCount++;
        log.warn("Failed to process item: itemId={}", item.getId(), e);
    }
}
log.info("Batch processing completed: total={}, success={}, failure={}",
    items.size(), successCount, failureCount);
```

**バッチの件数会計:** 集約ログでは、success（成功）、rejected（業務NG）、failed（技術失敗）の3区分に分ける。`total = success + rejected + failed` を検証し、完了ログに3区分と合計を出す。成功/失敗の2区分だけだと、業務NGが技術失敗に混ざり、障害判断を誤る。

### 2. サンプリング: N件ごとに進捗をログ出力する
```java
for (int i = 0; i < items.size(); i++) {
    process(items.get(i));
    if (i % 100 == 0) {
        log.info("Processing progress: {}/{}", i, items.size());
    }
}
```

### 3. TRACEレベルを活用する
ループ内の個別アイテムのログが必要な場面では、TRACEレベルを使う。本番ではTRACEを明示的に無効にする（例: logbackのrootをINFO、NestJSのloggerオプションを`['log','warn','error']`にする）。「通常は無効」という前提に頼らず、設定で保証する。単一ファイルのレビューでTRACEを追加する場合、本番レベル設定が別ファイルなら、レビュー結果に「本番設定でTRACE/verboseを無効にする必要がある」と明記する。

```java
for (Item item : items) {
    log.trace("Processing item: itemId={}", item.getId());
    process(item);
}
```

### 4. エラーだけを個別にログ出力する
正常系は集約し、異常系だけ個別にログを残すのが、最もバランスの取れたアプローチ。上記「集約ログ」パターンの例がこれに該当する。

## 既存ログのレビュー手順

「ログレベルを見直して」「デバッグしやすくして」と言われた場合は、既存のログ文を以下の順で確認する。上から順に直す。

1. **機密情報**: パスワード、トークン、個人情報が出力されていないか。見つけたら最優先でマスクする
2. **レベルの妥当性**: そのログを「誰が、いつ、何のために読むか」で判定する
   - 本番で常時見たいビジネスイベント → INFO
   - 外部I/Oや再現性のない値 → DEBUG
   - 想定内の失敗・リトライ（最終失敗） → WARN
   - 復旧不能でアラート対象 → ERROR
   - 開発時だけの詳細追跡 → TRACE
3. **重複**: 同じ例外をcatchしてWARNで出し、上位でもERRORで出していないか。例外スタックをログする層を1つに決め、再スローのみの層は例外スタックをログしない（結果メトリクスのDEBUGは可）
4. **粒度**: 1つのログに詰め込みすぎていないか。イベント名 + 識別子 + 結果の3要素に絞る
5. **出力元**: クラス/モジュール単位のロガーを使っているか。`console.log` や匿名ロガーが残っていないか

**レビュー結果の書き方:** 修正が必要な箇所は「ファイル:行 / 現在のレベル / あるべきレベル / 理由」の形で一覧にする。行番号は修正前のファイルを基準にする。理由には上記1〜5のどれに該当するかを書く。

## 新規コードでのロギング設計

新しく機能を実装するときは、コードを書く前にログポイントを決める。

1. **ビジネス境界を洗い出す**: ユーザーや運用チームが知りたい処理の開始・完了・失敗はどこか（→ INFO）
2. **外部要因を洗い出す**: 外部API、DB、ファイル、キャッシュ、設定値など、結果が毎回変わる箇所（→ DEBUG）
3. **失敗経路を洗い出す**: どこで例外が起き、どこで処理を継続/中断するか（→ WARN / ERROR）
4. **追跡キーを決める**: リクエストID、注文ID、ジョブIDなど、ログを横断して突き合わせるID（→ MDC / child logger）
5. **ログ項目をイベント単位で固定する**: 開始ログには開始時点で分かる項目（識別子、入力件数など）だけを入れる。結果件数・成否・所要時間は完了ログに入れる。開始と完了で同じ項目を無理に揃えない

**開始時点の識別子:** 開始時点で存在しないID（DB採番前のorderIdなど）は開始ログに含めない。代わりに、その時点で分かる相関キー（customerId、リクエストID、ジョブID）を使い、採番後のログからIDを含める。

**設計メモの例:**

```text
処理: 注文確定
INFO  開始: customerId, itemCount          # 開始時点で確定する項目だけ
DEBUG 在庫引当結果: orderId, reserved, remainingStock
DEBUG 決済API: orderId, status, latencyMs
WARN  メール送信失敗: orderId, userId, リトライ予定
INFO  完了: orderId, status, totalAmount, elapsedMs
```

**異常終了:** バッチが途中で継続不能になった場合は、完了INFOを出さず、ERRORで1回記録する（開始ログとのペアは正常終了時のみ）。ERRORには処理済み件数と経過時間を含める。後片付け（close/flush）の失敗は、処理結果が確定していれば非致命的なWARNとし、完了INFOは出す。処理結果が未確定なら異常終了としてERRORにする。ジョブ境界では、ERRORを1回出した後に結果オブジェクト（FAILED/ABORTED）を返すか、再スローするかを設計メモに明記する。どちらでもよいが、呼び出し元は同じ例外スタックをログしない。

**バッチ設計の追加ルール:**
- **per-item スロットの所有者**: 1入力アイテムにつきDEBUG/TRACEを合計1本までとする場合、複数の候補（API結果、DB結果、行処理の開始など）があるときは、調査価値が最も高い1イベントにスロットを割り当て、他のイベントの情報はそのログの項目に集約する。
- **開始項目が開始前に確定しない場合**: 総件数のように処理を進めないと確定しない項目を開始ログに要求された場合の既定は、CSVを事前に読み取って総件数を確定してから開始ログを出す（読込失敗はERRORのみ）。受付ログを分けるのは、読込に時間がかかり開始を早く可視化したい場合に限る。どちらにするかを設計メモに明記する。
- **行の最終状態の優先順位**: 1行が業務NGと技術失敗の両方に該当する場合（例: 検証NGだが理由のDB保存に失敗）は、その行を再実行する必要があるかで分類する。再実行が必要なら technicalFailure、不要なら businessNG として数え、完了サマリの3区分が total と再実行対象に整合することを確認する。
- **複数ステージのバッチ**: 1アイテムがAPI→DBのように複数ステージを持つ場合、DEBUG/TRACEの枠は最終的に成功したステージの1本に使う。成功した行は、APIとDBの結果を1本のDEBUGにまとめる（例: apiStatusとdbStatusを同じログに含める）。ステージごとにDEBUGを出すと枠を超える。後続ステージが失敗したら、先行ステージの成功DEBUGは残し、失敗WARNを1本出す（DEBUG/TRACEの上限にWARNは含めない）。総件数を事前読み取りしてから開始ログを出す場合は、elapsedMsの起点（ジョブ呼び出し時点か開始ログ時点か）を設計メモに明記する。per-item TRACEを省略する代わりに、ジョブ/チャンクのフェーズ遷移（CSV_LOADED、PROCESSING_DONE、CLEANUP）をTRACEで記録してよい（ジョブあたり数本）。

## 実践的なチェックリスト

コードにログを追加・レビュー・設計する際、以下の観点で確認する:

1. **副作用のあるpublicメソッドにTRACEの開始/終了ログがあるか？（INFOのビジネス開始/完了と重複する場合はINFOに寄せてよい）**
2. **外部連携やDB操作など再現性のない箇所にDEBUGログがあるか？**
3. **ビジネス上重要な処理にINFOの開始/終了ログがあるか？**
4. **catchブロックで例外を記録する場合、WARNで例外オブジェクトも渡しているか？（上位で再スローする場合は二重ログに注意）**
5. **機密情報がログに含まれていないか？**
6. **ロガーはクラス/モジュール単位で設定されているか？**
7. **ループ内のログは適切に制御されているか？**
8. **同じ例外を複数層でログ出力していないか？（例外の所有層を1つに決め、再スロー層はログしない）**
9. **新規コードでは、実装前にログポイントと追跡キーを決めたか？**

## 言語別のロガー設定の推奨

### Java
- **ロガーライブラリ**: SLF4J + Logback（または Log4j2）
- **ロガー取得**: `LoggerFactory.getLogger(ClassName.class)`
- **パラメータ化メッセージ**: `{}` プレースホルダーを使う（文字列結合しない）

### Kotlin
- **ロガーライブラリ**: kotlin-logging（SLF4J ラッパー）または直接SLF4J
- **ロガー取得**: `KotlinLogging.logger {}` またはcompanion objectで宣言
- **パッケージ**: kotlin-logging 3.x以降は `io.github.oshai.kotlinlogging.KotlinLogging`、2.x以前は `mu.KotlinLogging`。依存バージョンを確認できない場合は `LoggerFactory.getLogger(...)` を既定にする
- **ラムダ式ログ**: `log.trace { "message: $value" }` の形式でコストを抑える（ログレベルが無効なら文字列生成自体をスキップできる）

### TypeScript / JavaScript
- **ロガーライブラリ**: winston, pino, NestJS Logger など
- **ロガー取得**: クラスのコンストラクタでchild loggerを生成
- **構造化ログ**: JSON形式での出力を推奨（ログ集約サービスとの相性がよい）
- **レベルの対応**: ガイドの5レベルとライブラリのAPI名は一致しない。以下の対応で読み替える

| ガイド | pino | winston | NestJS Logger |
|---|---|---|---|
| TRACE | `trace` | `silly`（またはカスタムレベル） | `verbose` |
| DEBUG | `debug` | `debug` | `debug` |
| INFO | `info` | `info` | `log` |
| WARN | `warn` | `warn` | `warn` |
| ERROR | `error` | `error` | `error` |

- **NestJS Logger の注意**: `trace` は存在しない（TRACEは`verbose`）。`warn(message, error)` は第2引数をスタックトレースとして扱わない。例外のスタックを残す場合は `error(message, error.stack)` を使う。5レベルを統一したい場合は、pino/winstonを使うか、`AppLogger` のような薄いアダプタを挟む
