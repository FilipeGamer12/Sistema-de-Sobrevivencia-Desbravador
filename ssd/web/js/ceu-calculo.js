/* Céu noturno offline do S.S.D.: contas de posição (estrelas, Sol, Lua e planetas) e o desenho do mapa do céu.
   Estrelas, constelações e linhas: d3-celestial, © 2015 Olaf Frohn (licença BSD-3), em ceu-dados.json.
   Sol e Lua: fórmulas de baixa precisão do Almanaque Náutico; planetas: elementos orbitais aproximados do JPL
   (válidos de 1800 a 2050). Erro de uns poucos décimos de grau, mais que suficiente para se orientar. */
(function (G) {
  const R = Math.PI / 180, sin = x => Math.sin(x * R), cos = x => Math.cos(x * R), norm = x => ((x % 360) + 360) % 360;
  const jd = date => date.getTime() / 864e5 + 2440587.5;
  // tempo sideral local, em graus
  const lst = (date, lon) => { const d = jd(date) - 2451545; return norm(280.46061837 + 360.98564736629 * d + lon); };
  // ascensão reta e declinação (graus) -> altura e azimute (graus; azimute a partir do Norte, pelo Leste)
  function altAz(ra, dec, lat, st) {
    const H = st - ra, sa = sin(dec) * sin(lat) + cos(dec) * cos(lat) * cos(H);
    const alt = Math.asin(Math.max(-1, Math.min(1, sa))) / R;
    const az = norm(Math.atan2(-sin(H) * cos(dec), cos(lat) * sin(dec) - sin(lat) * cos(dec) * cos(H)) / R);
    return [alt, az];
  }
  const obliq = d => 23.439 - 4e-7 * d;
  function eclToEq(lam, bet, d) {
    const e = obliq(d);
    const ra = norm(Math.atan2(sin(lam) * cos(e) - Math.tan(bet * R) * sin(e), cos(lam)) / R);
    const dec = Math.asin(sin(bet) * cos(e) + cos(bet) * sin(e) * sin(lam)) / R;
    return [ra, dec];
  }
  function sun(date) {
    const d = jd(date) - 2451545, g = norm(357.528 + 0.9856003 * d);
    const lam = norm(280.460 + 0.9856474 * d + 1.915 * sin(g) + 0.020 * sin(2 * g));
    return { lam, eq: eclToEq(lam, 0, d) };
  }
  function moon(date) {
    const d = jd(date) - 2451545;
    const L = 218.316 + 13.176396 * d, M = 134.963 + 13.064993 * d, F = 93.272 + 13.229350 * d;
    const D = 297.850 + 12.190749 * d, Ms = 357.529 + 0.98560028 * d;
    const lam = norm(L + 6.289 * sin(M) + 1.274 * sin(2 * D - M) + 0.658 * sin(2 * D) + 0.214 * sin(2 * M) - 0.186 * sin(Ms) - 0.114 * sin(2 * F));
    const bet = 5.128 * sin(F);
    const el = norm(lam - sun(date).lam);                 // 0 = nova, 180 = cheia
    return { lam, eq: eclToEq(lam, bet, d), elong: el, lit: (1 - cos(el)) / 2, waxing: el < 180 };
  }
  // a, e, I, L, longitude do periélio, nodo — valor em J2000 e variação por século
  const EL = {
    terra: [[1.00000261, 0.00000562], [0.01671123, -0.00004392], [-0.00001531, -0.01294668], [100.46457166, 35999.37244981], [102.93768193, 0.32327364], [0, 0]],
    Vênus: [[0.72333566, 0.0000039], [0.00677672, -0.00004107], [3.39467605, -0.0007889], [181.9790995, 58517.81538729], [131.60246718, 0.00268329], [76.67984255, -0.27769418]],
    Marte: [[1.52371034, 0.00001847], [0.0933941, 0.00007882], [1.84969142, -0.00813131], [-4.55343205, 19140.30268499], [-23.94362959, 0.44441088], [49.55953891, -0.29257343]],
    Júpiter: [[5.202887, -0.00011607], [0.04838624, -0.00013253], [1.30439695, -0.00183714], [34.39644051, 3034.74612775], [14.72847983, 0.21252668], [100.47390909, 0.20469106]],
    Saturno: [[9.53667594, -0.0012506], [0.05386179, -0.00050991], [2.48599187, 0.00193609], [49.95424423, 1222.49362201], [92.59887831, -0.41897216], [113.66242448, -0.28867794]],
  };
  function helio(k, T) {
    const [a, e, I, L, wb, O] = EL[k].map(([v, r]) => v + r * T);
    const w = wb - O; let M = norm(L - wb); if (M > 180) M -= 360;
    let E = M + (e / R) * sin(M);
    for (let i = 0; i < 6; i++) E -= (E - (e / R) * sin(E) - M) / (1 - e * cos(E));
    const x = a * (cos(E) - e), y = a * Math.sqrt(1 - e * e) * sin(E);
    return [(cos(w) * cos(O) - sin(w) * sin(O) * cos(I)) * x + (-sin(w) * cos(O) - cos(w) * sin(O) * cos(I)) * y,
            (cos(w) * sin(O) + sin(w) * cos(O) * cos(I)) * x + (-sin(w) * sin(O) + cos(w) * cos(O) * cos(I)) * y,
            (sin(w) * sin(I)) * x + (cos(w) * sin(I)) * y];
  }
  function planets(date) {
    const d = jd(date) - 2451545, T = d / 36525, t = helio('terra', T);
    return Object.keys(EL).filter(k => k !== 'terra').map(k => {
      const p = helio(k, T), x = p[0] - t[0], y = p[1] - t[1], z = p[2] - t[2];
      const lam = norm(Math.atan2(y, x) / R), bet = Math.atan2(z, Math.hypot(x, y)) / R;
      return { name: k, eq: eclToEq(lam, bet, d) };
    });
  }
  const moonName = m => { const e = m.elong;
    return e < 12 || e > 348 ? 'Lua nova' : e < 80 ? 'Lua crescente' : e < 100 ? 'Quarto crescente' : e < 168 ? 'Crescente gibosa'
      : e < 192 ? 'Lua cheia' : e < 260 ? 'Minguante gibosa' : e < 280 ? 'Quarto minguante' : 'Lua minguante'; };
  const DIRS = ['Norte', 'Nordeste', 'Leste', 'Sudeste', 'Sul', 'Sudoeste', 'Oeste', 'Noroeste'];
  const dirName = az => DIRS[Math.round(norm(az) / 45) % 8];
  // ponto no grande círculo de a até b (t=0 em a, t=1 em b, t>1 continua depois de b)
  function slerp([ra1, de1], [ra2, de2], t) {
    const v = (ra, de) => [cos(de) * cos(ra), cos(de) * sin(ra), sin(de)];
    const a = v(ra1, de1), b = v(ra2, de2), om = Math.acos(a[0] * b[0] + a[1] * b[1] + a[2] * b[2]);
    const k1 = Math.sin((1 - t) * om) / Math.sin(om), k2 = Math.sin(t * om) / Math.sin(om);
    const p = a.map((x, i) => k1 * x + k2 * b[i]);
    return [norm(Math.atan2(p[1], p[0]) / R), Math.asin(Math.max(-1, Math.min(1, p[2]))) / R];
  }
  G.Ceu = { jd, lst, altAz, sun, moon, planets, moonName, dirName, slerp, norm };
})(typeof window !== 'undefined' ? window : globalThis);
