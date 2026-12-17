package lang;

import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/** Compiles and executes emitted C for structural CSE and exact binary64 constants. Requires a C99 compiler (cc). */
public final class CEmissionRegressionTest {
    private static int checks;
    private static void require(boolean ok, String name) {
        checks++;
        if (!ok) throw new AssertionError(name);
    }
    private static void rejects(Rational value, String name) {
        try {
            CodeGenerator.toCFunction("bad", new Const(value), List.of());
            throw new AssertionError(name);
        } catch (IllegalArgumentException expected) {
            checks++;
        }
    }
    private static int count(String text, String needle) {
        int count = 0;
        for (int at = text.indexOf(needle); at >= 0; at = text.indexOf(needle, at + needle.length())) count++;
        return count;
    }
    private static String run(ProcessBuilder builder) throws Exception {
        builder.redirectErrorStream(true);
        Process process = builder.start();
        byte[] bytes;
        try (var input = process.getInputStream()) {
            bytes = input.readAllBytes();
        }
        if (!process.waitFor(60, TimeUnit.SECONDS)) {
            process.destroyForcibly();
            throw new AssertionError("C compiler or generated executable timed out");
        }
        String output = new String(bytes, StandardCharsets.UTF_8);
        if (process.exitValue() != 0) {
            throw new AssertionError("C process failed with exit " + process.exitValue() + ": " + output);
        }
        return output;
    }
    public static void main(String[] args) throws Exception {
        Exp shared = Interpreter.parseString("(sin(x)+x^2)*(sin(x)+x^2)+(sin(x)+x^2)");
        String source = CodeGenerator.toCFunction("shared", shared, List.of("x"));
        require(source.contains("double _symsat"), "C temporary emitted");
        require(count(source, "sin(") == 1, "C sin evaluated once");
        require(count(source, "pow(") == 1, "C power evaluated once");
        require(!CodeGenerator.toCFunction("plain", Interpreter.parseString("x+1"), List.of("x")).contains("double _symsat"),
                "C no needless temporary");
        require(source.equals(CodeGenerator.toCFunction("shared", shared, List.of("x"))),
                "C deterministic CSE source");

        Rational overflow = new Rational(BigInteger.ONE.shiftLeft(1024), BigInteger.ONE);
        Rational underflow = new Rational(BigInteger.ONE, BigInteger.ONE.shiftLeft(1075));
        Rational roundedOverflow = new Rational(BigInteger.ONE.shiftLeft(1024).subtract(BigInteger.ONE.shiftLeft(970)),
                BigInteger.ONE);
        rejects(overflow, "C overflow rejection");
        rejects(underflow, "C underflow-to-zero rejection");
        rejects(roundedOverflow, "C rounded overflow rejection");

        Map<String,Rational> constants = new LinkedHashMap<>();
        constants.put("third", Rational.of("1/3"));
        constants.put("negative", Rational.of("-7/3"));
        constants.put("smallest", new Rational(BigInteger.ONE, BigInteger.ONE.shiftLeft(1074)));
        constants.put("minNormal", new Rational(BigInteger.ONE, BigInteger.ONE.shiftLeft(1022)));
        constants.put("largest", new Rational(BigInteger.ONE.shiftLeft(1024).subtract(BigInteger.ONE.shiftLeft(971)),
                BigInteger.ONE));
        require(CodeGenerator.toCFunction("third", new Const(Rational.of("1/3")), List.of())
                .contains("0x1.5555555555555p-2"), "C exact binary64 literal emitted");

        StringBuilder program = new StringBuilder("#include <stdint.h>\n#include <string.h>\n");
        program.append(source);
        for (Map.Entry<String,Rational> entry : constants.entrySet())
            program.append(CodeGenerator.toCFunction(entry.getKey(), new Const(entry.getValue()), List.of()));
        program.append("\nint main(void) {\n");
        program.append("    double xs[] = {-3.0, -1.0, -0.0, 0.0, 0.25, 1.0, 3.0};\n");
        program.append("    for (unsigned i = 0; i < sizeof(xs) / sizeof(xs[0]); i++) {\n");
        program.append("        double x = xs[i];\n");
        program.append("        double term = sin(x) + pow(x, 2.0);\n");
        program.append("        double expected = term * term + term;\n");
        program.append("        double got = shared(x);\n");
        program.append("        if (fabs(expected - got) > 1.0e-12 * (1.0 + fabs(expected))) return 2;\n");
        program.append("    }\n");
        double[] expectedConstants = {1.0 / 3.0, -7.0 / 3.0, Double.MIN_VALUE, Double.MIN_NORMAL, Double.MAX_VALUE};
        int index = 0;
        for (String name : constants.keySet()) {
            long bits = Double.doubleToLongBits(expectedConstants[index++]);
            program.append("    { double got = ").append(name)
                .append("(); uint64_t bits; memcpy(&bits, &got, sizeof bits); if (bits != 0x")
                .append(Long.toUnsignedString(bits, 16)).append("ULL) return 3; }\n");
        }
        program.append("    return 0;\n}\n");

        Path directory = Files.createTempDirectory("symsat-c-emission-");
        try {
            Path sourceFile = directory.resolve("emitted_case.c");
            Path executable = directory.resolve("emitted_case");
            Files.writeString(sourceFile, program.toString());
            String compiler = System.getenv().getOrDefault("CC", "cc");
            run(new ProcessBuilder(compiler, "-std=c99", "-O0", "-o", executable.toString(),
                    sourceFile.toString(), "-lm").directory(directory.toFile()));
            require(Files.exists(executable), "C source compiles");
            String output = run(new ProcessBuilder(executable.toString()).directory(directory.toFile()));
            require(output.isEmpty(), "C CSE and constants runtime values match");
        } finally {
            try (var paths = Files.walk(directory)) {
                for (Path path : (Iterable<Path>) paths.sorted(Comparator.reverseOrder())::iterator) Files.delete(path);
            }
        }
        System.out.println("PASS: " + checks + " C code generation checks");
    }
}
