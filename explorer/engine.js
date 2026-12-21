// All measures use the assigned timeout episodes. Ratios follow the linear mixing step.
function point(pair, p, query, penalty, metric) {
  function mean(key) {
    const a = pair.pre[key] / pair.pre.n, b = pair.post[key] / pair.post.n;
    return (1 - p) * a + p * b;
  }
  const success = mean('success'), duplicate = mean('duplicate'), verified = mean('verified');
  const loss = metric === 'api' ? mean('nano') / 1000
    : mean('writes') + query * mean('reads') + penalty * duplicate;
  return { success, duplicate, verified, loss, cost: success > 0 ? loss / success : null };
}

function boundaries(data, q, d, metric) {
  // The numerator of the difference of the two ratios is at most quadratic.
  function difference(p) {
    const a = point(data.bounded, p, q, d, metric), b = point(data.plain, p, q, d, metric);
    return a.loss * b.success - b.loss * a.success;
  }
  const c = difference(0), end = difference(1), mid = difference(.5);
  const a = 2 * (end + c - 2 * mid), b = end - c - a;
  const roots = [];
  const small = 1e-10;
  if (Math.abs(a) < small) {
    if (Math.abs(b) >= small) roots.push(-c / b);
  } else {
    const delta = b * b - 4 * a * c;
    if (delta > small) {
      const v = Math.sqrt(delta);
      roots.push((-b - v) / (2 * a), (-b + v) / (2 * a));
    }
  }
  return roots.filter(x => x > small && x < 1 - small).sort((x,y) => x - y);
}
