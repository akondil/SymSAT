package lang;

import javax.tools.ToolProvider;
import java.io.*;
import java.net.URLClassLoader;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** Java code-generation microbenchmark for original vs simplified expressions.
 * Line: id \t inputExpr \t outputExpr */
public final class CodegenBenchmark {
    private static String quote(String value) {
        StringBuilder out=new StringBuilder("\"");
        for(char c:value.toCharArray()) {
            if(c=='"'||c=='\\')out.append('\\').append(c);
            else if(c=='\n')out.append("\\n");
            else if(c=='\r')out.append("\\r");
            else if(c=='\t')out.append("\\t");
            else if(c<32)out.append(String.format(Locale.ROOT,"\\u%04x",(int)c));
            else out.append(c);
        }
        return out.append('"').toString();
    }
    private static Set<String> symbols(Exp expression) {
        Set<String> names=new TreeSet<>();
        expression.accept(new Visitor<Void>() {
            public Void visit(Const e) { return null; }
            public Void visit(Symbol e) { if(!e.isPatternVariable()) names.add(e.name); return null; }
            private Void pair(Exp a, Exp b) { a.accept(this); b.accept(this); return null; }
            public Void visit(Plus e) { return pair(e.a,e.b); }
            public Void visit(Minus e) { return pair(e.a,e.b); }
            public Void visit(Multiply e) { return pair(e.a,e.b); }
            public Void visit(Divide e) { return pair(e.a,e.b); }
            public Void visit(Power e) { return pair(e.base,e.exp); }
            public Void visit(UnaryMinus e) { e.a.accept(this); return null; }
            public Void visit(FunctionCall e) { for(Exp a:e.args) a.accept(this); return null; }
        });
        return names;
    }
    private static String benchMethod(String name, String target, List<String> params) {
        StringBuilder sb=new StringBuilder();
        sb.append("public static double ").append(name).append("(int n, double seed) {\n");
        for (int i=0;i<params.size();i++) sb.append("    double ").append(params.get(i)).append(" = 0.0;\n");
        sb.append("    double acc = 0.0;\n    for (int i = 0; i < n; i++) {\n");
        for (int i=0;i<params.size();i++)
            sb.append("        ").append(params.get(i)).append(" = seed + ").append(0.37*(i+1))
              .append(" + i * 1.0e-7;\n");
        sb.append("        acc += ").append(target).append("(");
        for (int i=0;i<params.size();i++) { if(i>0) sb.append(", "); sb.append(params.get(i)); }
        sb.append(");\n    }\n    return acc;\n}\n");
        return sb.toString();
    }
    private static double measure(java.lang.reflect.Method method, int n, double seed) throws Exception {
        return (Double) method.invoke(null, n, seed);
    }
    public static void main(String[] args) throws Exception {
        BufferedReader input=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8));
        PrintWriter output=new PrintWriter(new OutputStreamWriter(System.out,StandardCharsets.UTF_8),true);
        for(String line;(line=input.readLine())!=null;) {
            String id="";
            try {
                String[] fields=line.split("\t",3);
                id=fields[0];
                if(fields.length!=3)throw new IllegalArgumentException("Expected id, input, output");
                Exp original=Interpreter.parseString(fields[1]);
                Exp simplified=Interpreter.parseString(fields[2]);
                Set<String> names=symbols(original);
                names.addAll(symbols(simplified));
                List<String> params=new ArrayList<>(names);
                String cls="CodegenCase";
                StringBuilder source=new StringBuilder("public class ").append(cls).append(" {\n");
                source.append(CodeGenerator.toJavaMethod("orig",original,params));
                source.append(CodeGenerator.toJavaMethod("simp",simplified,params));
                source.append(benchMethod("benchOrig","orig",params));
                source.append(benchMethod("benchSimp","simp",params));
                source.append("}\n");
                Path dir=Files.createTempDirectory("symsat-codegen-");
                try {
                    Path file=dir.resolve(cls+".java");
                    Files.writeString(file,source.toString());
                    int rc=ToolProvider.getSystemJavaCompiler().run(null,null,null,"-d",dir.toString(),file.toString());
                    if(rc!=0)throw new IllegalStateException("Generated Java did not compile");
                    try(URLClassLoader loader=new URLClassLoader(new java.net.URL[]{dir.toUri().toURL()})) {
                        Class<?> generated=loader.loadClass(cls);
                        java.lang.reflect.Method orig=generated.getMethod("benchOrig",int.class,double.class);
                        java.lang.reflect.Method simp=generated.getMethod("benchSimp",int.class,double.class);
                        for(int w=0;w<8;w++) { measure(orig,20000,0.7); measure(simp,20000,0.7); }
                        int n=500000;
                        List<Double> origSamples=new ArrayList<>(), simpSamples=new ArrayList<>();
                        for(int r=0;r<9;r++) {
                            long t0=System.nanoTime(); measure(orig,n,0.7); origSamples.add((System.nanoTime()-t0)/(double)n);
                            t0=System.nanoTime(); measure(simp,n,0.7); simpSamples.add((System.nanoTime()-t0)/(double)n);
                        }
                        Collections.sort(origSamples); Collections.sort(simpSamples);
                        double origNs=origSamples.get(origSamples.size()/2);
                        double simpNs=simpSamples.get(simpSamples.size()/2);
                        output.println("{\"id\":"+quote(id)+",\"status\":\"OK\",\"parameters\":"+quote(String.join(",",params))
                                +",\"input_nodes\":"+BenchmarkSuite.countNodes(original)
                                +",\"output_nodes\":"+BenchmarkSuite.countNodes(simplified)
                                +",\"input_source_bytes\":"+CodeGenerator.toJavaMethod("orig",original,params).length()
                                +",\"output_source_bytes\":"+CodeGenerator.toJavaMethod("simp",simplified,params).length()
                                +",\"orig_ns_per_call\":"+origNs+",\"simp_ns_per_call\":"+simpNs
                                +",\"speedup\":"+(simpNs>0?origNs/simpNs:0)+"}");
                    }
                } finally {
                    try(java.util.stream.Stream<Path> files=Files.walk(dir)) {
                        for(Path f:(Iterable<Path>)files.sorted(Comparator.reverseOrder())::iterator)Files.delete(f);
                    }
                }
            } catch(Exception | TokenMgrError error) {
                output.println("{\"id\":"+quote(id)+",\"status\":\"ERROR\","
                        +"\"error\":"+quote(error.getClass().getSimpleName()+": "+error.getMessage())+"}");
            }
        }
    }
}
