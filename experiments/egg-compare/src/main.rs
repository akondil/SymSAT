use egg::{rewrite as rw, *};
use std::io::{self, BufRead, Write};
use std::str::FromStr;
use std::time::Instant;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct Rat { n: i64, d: i64 }

impl Rat {
    fn new(n: i64, d: i64) -> Option<Rat> {
        if d == 0 { return None; }
        let mut n = n as i128;
        let mut d = d as i128;
        if d < 0 { n = -n; d = -d; }
        let g = gcd(n.abs(), d.abs());
        if g != 0 { n /= g; d /= g; }
        if n > i64::MAX as i128 || n < i64::MIN as i128 || d > i64::MAX as i128 { return None; }
        Some(Rat { n: n as i64, d: d as i64 })
    }
    fn add(a: Rat, b: Rat) -> Option<Rat> {
        Rat::new((a.n as i128 * b.d as i128 + b.n as i128 * a.d as i128) as i64,
                 (a.d as i128 * b.d as i128) as i64)
    }
    fn sub(a: Rat, b: Rat) -> Option<Rat> {
        Rat::new((a.n as i128 * b.d as i128 - b.n as i128 * a.d as i128) as i64,
                 (a.d as i128 * b.d as i128) as i64)
    }
    fn mul(a: Rat, b: Rat) -> Option<Rat> {
        Rat::new((a.n as i128 * b.n as i128) as i64, (a.d as i128 * b.d as i128) as i64)
    }
    fn div(a: Rat, b: Rat) -> Option<Rat> {
        if b.n == 0 { return None; }
        Rat::new((a.n as i128 * b.d as i128) as i64, (a.d as i128 * b.n as i128) as i64)
    }
    fn neg(a: Rat) -> Option<Rat> { Rat::new(-a.n, a.d) }
    fn pow(a: Rat, e: i64) -> Option<Rat> {
        if e == 0 { return Some(Rat { n: 1, d: 1 }); }
        if e < 0 && a.n == 0 { return None; }
        if e.abs() > 64 { return None; }
        let mut n = a.n as i128;
        let mut d = a.d as i128;
        let mut rn: i128 = 1;
        let mut rd: i128 = 1;
        let mut k = e.abs();
        while k > 0 {
            if k & 1 == 1 { rn = rn.checked_mul(n)?; rd = rd.checked_mul(d)?; }
            n = n.checked_mul(n)?; d = d.checked_mul(d)?;
            k >>= 1;
        }
        if e < 0 { std::mem::swap(&mut rn, &mut rd); }
        if rn > i64::MAX as i128 || rn < i64::MIN as i128 || rd > i64::MAX as i128 { return None; }
        Rat::new(rn as i64, rd as i64)
    }
}
fn gcd(mut a: i128, mut b: i128) -> i128 {
    while b != 0 { let t = a % b; a = b; b = t; }
    if a == 0 { 1 } else { a }
}
impl std::fmt::Display for Rat {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        if self.d == 1 { write!(f, "{}", self.n) } else { write!(f, "{}/{}", self.n, self.d) }
    }
}
impl FromStr for Rat {
    type Err = String;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        let mut parts = s.split('/');
        let n: i64 = parts.next().ok_or_else(|| s.to_string())?.parse().map_err(|_| s.to_string())?;
        let d: i64 = match parts.next() {
            Some(x) => x.parse().map_err(|_| s.to_string())?,
            None => 1,
        };
        Rat::new(n, d).ok_or_else(|| s.to_string())
    }
}

define_language! {
    enum Expr {
        "+" = Add([Id; 2]),
        "-" = Sub([Id; 2]),
        "*" = Mul([Id; 2]),
        "/" = Div([Id; 2]),
        "^" = Pow([Id; 2]),
        "neg" = Neg([Id; 1]),
        "sin" = Sin([Id; 1]),
        "cos" = Cos([Id; 1]),
        "exp" = Exp([Id; 1]),
        "ln" = Ln([Id; 1]),
        Rat(Rat),
        Symbol(Symbol),
    }
}

#[derive(Default)]
struct Fold;

impl Analysis<Expr> for Fold {
    type Data = Option<Rat>;
    fn make(egraph: &EGraph<Expr, Self>, enode: &Expr) -> Self::Data {
        let x = |i: &Id| egraph[*i].data;
        match enode {
            Expr::Rat(r) => Some(*r),
            Expr::Neg([a]) => Rat::neg(x(a)?),
            Expr::Add([a, b]) => Rat::add(x(a)?, x(b)?),
            Expr::Sub([a, b]) => Rat::sub(x(a)?, x(b)?),
            Expr::Mul([a, b]) => Rat::mul(x(a)?, x(b)?),
            Expr::Div([a, b]) => Rat::div(x(a)?, x(b)?),
            Expr::Pow([a, b]) => {
                let e = x(b)?;
                if e.d != 1 { return None; }
                Rat::pow(x(a)?, e.n)
            }
            _ => None,
        }
    }
    fn merge(&mut self, to: &mut Self::Data, from: Self::Data) -> DidMerge {
        merge_option(to, from, |a, b| {
            assert_eq!(*a, b, "Merged non-equal constants");
            DidMerge(false, false)
        })
    }
    fn modify(egraph: &mut EGraph<Expr, Self>, id: Id) {
        if let Some(c) = egraph[id].data {
            let added = egraph.add(Expr::Rat(c));
            egraph.union(id, added);
        }
    }
}

fn rules() -> Vec<Rewrite<Expr, Fold>> {
    let mut rs = vec![
        rw!("add-zero"; "(+ ?x 0)" => "?x"),
        rw!("mul-zero"; "(* ?x 0)" => "0"),
        rw!("mul-one"; "(* ?x 1)" => "?x"),
        rw!("div-one"; "(/ ?x 1)" => "?x"),
        rw!("div-same"; "(/ ?x ?x)" => "1"),
        rw!("sub-self"; "(- ?x ?x)" => "0"),
        rw!("pow-zero"; "(^ ?x 0)" => "1"),
        rw!("pow-one"; "(^ ?x 1)" => "?x"),
        rw!("add-neg"; "(+ ?a (neg ?b))" => "(- ?a ?b)"),
        rw!("mul-neg"; "(* ?a (neg ?b))" => "(neg (* ?a ?b))"),
        rw!("assoc-add"; "(+ (+ ?a ?b) ?c)" => "(+ ?a (+ ?b ?c))"),
        rw!("pythagorean"; "(+ (^ (sin ?x) 2) (^ (cos ?x) 2))" => "1"),
    ];
    rs.extend(rw!("distrib"; "(* ?x (+ ?y ?z))" <=> "(+ (* ?x ?y) (* ?x ?z))"));
    rs.extend(rw!("assoc-mul-div"; "(/ (* ?a ?b) ?c)" <=> "(* ?a (/ ?b ?c))"));
    rs.push(rw!("comm-add"; "(+ ?a ?b)" => "(+ ?b ?a)"));
    rs.push(rw!("comm-mul"; "(* ?a ?b)" => "(* ?b ?a)"));
    rs
}

fn quote(value: &str) -> String {
    let mut out = String::from("\"");
    for c in value.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 32 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}
fn stop_name(r: &Option<StopReason>) -> &'static str {
    match r {
        None => "NONE",
        Some(StopReason::Saturated) => "FIXED_POINT",
        Some(StopReason::IterationLimit(_)) => "ITERATION_LIMIT",
        Some(StopReason::NodeLimit(_)) => "NODE_LIMIT",
        Some(StopReason::TimeLimit(_)) => "TIME_LIMIT",
        Some(StopReason::Other(s)) if s == "COST_LOWER_BOUND" => "COST_LOWER_BOUND",
        Some(StopReason::Other(_)) => "OTHER",
    }
}

fn main() {
    let stdin = io::stdin();
    let mut out = io::stdout();
    let rs = rules();
    for line in stdin.lock().lines() {
        let line = match line { Ok(l) => l, Err(_) => continue };
        let fields: Vec<&str> = line.split('\t').collect();
        let id = fields.get(0).copied().unwrap_or("");
        if fields.len() != 5 {
            writeln!(out, "{{\"id\":{},\"status\":\"ERROR\",\"error\":\"Expected 5 fields\"}}", quote(id)).ok();
            continue;
        }
        let iter_limit: usize = match fields[2].parse() { Ok(v) => v, Err(_) => 0 };
        let node_limit: usize = match fields[3].parse() { Ok(v) => v, Err(_) => 0 };
        let text = fields[4];
        let expr: RecExpr<Expr> = match text.parse() { Ok(e) => e, Err(e) => {
            writeln!(out, "{{\"id\":{},\"status\":\"ERROR\",\"error\":{}}}", quote(id), quote(&format!("parse: {:?}", e))).ok();
            continue;
        }};
        let input_cost = AstSize.cost_rec(&expr);
        let start = Instant::now();
        let runner = Runner::<Expr, Fold>::default()
            .with_iter_limit(iter_limit)
            .with_node_limit(node_limit)
            .with_expr(&expr)
            .with_hook(|runner| {
                let root = runner.roots[0];
                let extractor = Extractor::new(&runner.egraph, AstSize);
                let (cost, _) = extractor.find_best(root);
                if cost <= 1 { Err("COST_LOWER_BOUND".to_string()) } else { Ok(()) }
            })
            .run(&rs);
        let root = runner.roots[0];
        let mut extractor = Extractor::new(&runner.egraph, AstSize);
        let (cost, best) = extractor.find_best(root);
        let elapsed = start.elapsed().as_nanos();
        let json = format!(
            "{{\"id\":{},\"engine\":\"egg\",\"status\":\"OK\",\"elapsed_ns\":{},\"expression\":{},\"input_nodes\":{},\"output_nodes\":{},\"cost\":{},\"eclasses\":{},\"enodes\":{},\"iterations\":{},\"stop_reason\":{}}}",
            quote(id), elapsed, quote(&best.to_string()), input_cost, cost, cost,
            runner.egraph.number_of_classes(), runner.egraph.total_number_of_nodes(),
            runner.iterations.len(), quote(stop_name(&runner.stop_reason))
        );
        writeln!(out, "{}", json).ok();
    }
}
