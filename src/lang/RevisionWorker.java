package lang;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;

/** Line-based worker for the revision study. Input parsing is outside solve timing.
 * Line format: id \t engine \t iterations \t nodeLimit \t maxWork \t maxBindings \t metric \t expression
 * engine: egraph | local_greedy ; metric: ast_size | operation_cost */
public final class RevisionWorker {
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
    private static long procValue(String name) {
        try {
            for (String line : Files.readAllLines(Path.of("/proc/self/status"))) {
                if (line.startsWith(name + ":")) {
                    String rest = line.substring(name.length() + 1).trim();
                    return Long.parseLong(rest.split("\\s+")[0]);
                }
            }
        } catch (Exception ignored) {}
        return -1;
    }
    public static void main(String[] args) throws IOException {
        BufferedReader input=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8));
        PrintWriter output=new PrintWriter(new OutputStreamWriter(System.out,StandardCharsets.UTF_8),true);
        for(String line;(line=input.readLine())!=null;) {
            String id="";
            try {
                String[] fields=line.split("\t",8);
                id=fields[0];
                if(fields.length!=8)throw new IllegalArgumentException("Expected id, engine, iterations, nodeLimit, maxWork, maxBindings, metric, expression");
                String engine=fields[1];
                int iterations=Integer.parseInt(fields[2]);
                int nodeLimit=Integer.parseInt(fields[3]);
                long maxWork=Long.parseLong(fields[4]);
                long maxBindings=Long.parseLong(fields[5]);
                String metric=fields[6];
                Exp expression=Interpreter.parseString(fields[7]);
                SearchLimits limits=new SearchLimits(iterations,nodeLimit,maxWork,maxBindings,65536,256,100000);
                limits.validateInput(expression);
                if(engine.equals("egraph")) {
                    CostFunction cost;
                    if(metric.equals("ast_size")) cost=CostFunction.AST_SIZE;
                    else if(metric.equals("operation_cost")) cost=CostFunction.OPERATION_COST;
                    else throw new IllegalArgumentException("Unknown metric");
                    Context context=new Context(Interpreter.getDefaultEquivalenceRules(), limits);
                    long start=System.nanoTime();
                    SimplificationResult result=context.simplifyDetailed(expression,cost);
                    long elapsed=System.nanoTime()-start;
                    output.println("{\"id\":"+quote(id)+",\"engine\":\"egraph\",\"status\":\"OK\","
                            +"\"elapsed_ns\":"+elapsed+",\"expression\":"+quote(result.expression.toString())
                            +",\"input_nodes\":"+BenchmarkSuite.countNodes(expression)
                            +",\"output_nodes\":"+BenchmarkSuite.countNodes(result.expression)
                            +",\"peak_rss_kb\":"+procValue("VmHWM")
                            +",\"search\":"+result.toJson()+"}");
                } else if(engine.equals("local_greedy")) {
                    long start=System.nanoTime();
                    Exp result=new SimplifyVisitor().simplify(expression);
                    long elapsed=System.nanoTime()-start;
                    SearchLimits.defaults().validateInput(result);
                    output.println("{\"id\":"+quote(id)+",\"engine\":\"local_greedy\",\"status\":\"OK\","
                            +"\"elapsed_ns\":"+elapsed+",\"expression\":"+quote(result.toString())
                            +",\"input_nodes\":"+BenchmarkSuite.countNodes(expression)
                            +",\"output_nodes\":"+BenchmarkSuite.countNodes(result)
                            +",\"peak_rss_kb\":"+procValue("VmHWM")+"}");
                } else throw new IllegalArgumentException("Unknown engine");
            } catch(Exception | TokenMgrError error) {
                output.println("{\"id\":"+quote(id)+",\"status\":\"ERROR\","
                        +"\"error\":"+quote(error.getClass().getSimpleName()+": "+error.getMessage())+"}");
            }
        }
    }
}
