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

**TypeScript の例:**
```typescript
async updateUserProfile(userId: number, request: UserProfileRequest): Promise<void> {
    this.logger.trace(`updateUserProfile started: userId=${userId}`);
    // ... 処理 ...
    this.logger.trace(`updateUserProfile completed: userId=${userId}`);
}
```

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

**原則**: 例外をcatchした場合、基本的にWARNレベルでログを出す。例外はそもそも「異常な状態」を表すものなので、たとえリカバリ可能であっても記録に残す価値がある。

**ただし例外がある場合:**
- ビジネス上想定済みの例外（例: 「該当データなし」で正常フローとして処理する場合）は、DEBUGに下げてもよい
- リトライで成功が見込める一時的なエラーは、リトライ中はDEBUG、最終的に失敗したらWARNまたはERROR
- 復旧不能な致命的エラーはERRORを使う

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
ループ内の個別アイテムのログが必要な場面では、TRACEレベルを使う。本番では通常TRACEは無効なのでパフォーマンスに影響しない。

```java
for (Item item : items) {
    log.trace("Processing item: itemId={}", item.getId());
    process(item);
}
```

### 4. エラーだけを個別にログ出力する
正常系は集約し、異常系だけ個別にログを残すのが、最もバランスの取れたアプローチ。上記「集約ログ」パターンの例がこれに該当する。

## 実践的なチェックリスト

コードにログを追加する際、以下の観点で確認する:

1. **副作用のあるpublicメソッドにTRACEの開始/終了ログがあるか？**
2. **外部連携やDB操作など再現性のない箇所にDEBUGログがあるか？**
3. **ビジネス上重要な処理にINFOの開始/終了ログがあるか？**
4. **catchブロックでWARNログを出しているか？（例外オブジェクトも渡しているか？）**
5. **機密情報がログに含まれていないか？**
6. **ロガーはクラス/モジュール単位で設定されているか？**
7. **ループ内のログは適切に制御されているか？**

## 言語別のロガー設定の推奨

### Java
- **ロガーライブラリ**: SLF4J + Logback（または Log4j2）
- **ロガー取得**: `LoggerFactory.getLogger(ClassName.class)`
- **パラメータ化メッセージ**: `{}` プレースホルダーを使う（文字列結合しない）

### Kotlin
- **ロガーライブラリ**: kotlin-logging（SLF4J ラッパー）または直接SLF4J
- **ロガー取得**: `KotlinLogging.logger {}` またはcompanion objectで宣言
- **ラムダ式ログ**: `log.trace { "message: $value" }` の形式でコストを抑える（ログレベルが無効なら文字列生成自体をスキップできる）

### TypeScript / JavaScript
- **ロガーライブラリ**: winston, pino, NestJS Logger など
- **ロガー取得**: クラスのコンストラクタでchild loggerを生成
- **構造化ログ**: JSON形式での出力を推奨（ログ集約サービスとの相性がよい）
