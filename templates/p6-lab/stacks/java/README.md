# Java / JVM — build + driver recipe

`openjdk-17-jdk-headless` and `maven` are baked in. Maven resolves through an
Aliyun mirror configured in `/root/.m2/settings.xml`. Targets needing a newer
JDK should install one via `p6_lab.py --provision` or record the version error as
a pending prerequisite.

## Build

Maven:

```bash
mvn -q -B -DskipTests package        # jar in target/
mvn -q -B -DskipTests dependency:build-classpath -Dmdep.outputFile=cp.txt
```

Gradle:

```bash
./gradlew --no-daemon assemble
```

Ant / plain javac:

```bash
find . -name '*.jar' -not -path './*/lib/*' -not -path './target/*' > libs.txt
CP="$(paste -sd: libs.txt)"
javac -cp "$CP" -d "$LAB/classes" $(find src -name '*.java')
```

## Driver shape

In-tree tests first — JUnit is the cheapest route to the sink:

```bash
DRIVER_CMD="mvn -q -B test -Dtest=<TestClass>#<testMethod>"
DRIVER_CMD="mvn -q -B test -Dtest=<TestClass> -DfailIfNoTests=false"
```

Otherwise a small `main` in the same package as the vulnerable class, run with
the same classpath:

```bash
cat > "$LAB/Driver.java" <<'EOF'
package com.example.pkg;

public class Driver {
    public static void main(String[] args) throws Exception {
        byte[] input = java.nio.file.Files.readAllBytes(
            java.nio.file.Path.of(args[0]));
        targetClass.vulnerableMethod(input);   // <-- cited sink
        System.out.println("driver: sink returned normally");
    }
}
EOF
CP="target/classes:$(cat cp.txt)"
javac -cp "$CP" -d "$LAB/classes" "$LAB/Driver.java"
java -cp "$LAB/classes:$CP" com.example.pkg.Driver "$LAB/input.bin"
```

Serialization / deserialization / SSRF / JNDI sinks: stand up the local
component and use `peer_recorder.py --mode http` as the remote endpoint, or an
embedded mock (WireMock is overkill here). Keep every endpoint on 127.0.0.1.

## Observe

```bash
OBSERVE_CMD="grep -nE 'Exception|Error|at com\.example|Caused by' $LAB/driver.log | head -40"
```

Quote the exception type plus the frame naming the cited sink. A `StackOverflowError`
for unbounded recursion, a `SerializationException` trace ending in the cited
`readObject`/`readObjectNoData`, or a logged outbound request to the loopback
peer are all quotable observations.