const find = selector => document.querySelector(selector);
const {prices, forecast, model, mae} = market;
const [date, openPrice, high, low, close] = prices.at(-1);
const {audit, late} = market;
const [nextDate, prediction, lower, upper] = forecast[late] ?? [];
const format = value => value.toLocaleString("vi-VN", {
    minimumFractionDigits: 2, maximumFractionDigits: 2
});
const displayDate = value => value.split("-").reverse().join("/");
const price = value => format(value) + " <span>USD/oz</span>";
function change(value, base) {
    const delta = value - base;
    const sign = delta > 0 ? "+" : "";
    const style = delta > 0 ? "up" : delta < 0 ? "down" : "";
    return '<span class="' + style + '">' + sign + format(delta) +
        " (" + sign + format(delta / base * 100) + "%)</span>";
}

find("#stamp").textContent = "Dữ liệu đến phiên " + displayDate(date);
find("#price").innerHTML = price(close);
find("#change").innerHTML = change(close, prices.at(-2)[4]);
find("#stats").innerHTML = [openPrice, high, low].map((value, i) =>
    "<div><label>" + ["Mở cửa", "Cao nhất", "Thấp nhất"][i] +
    "</label>" + format(value) + "</div>").join("");
if (nextDate) {
    find("#next").textContent = "Phiên dự kiến " + displayDate(nextDate);
    find("#estimate").innerHTML = price(prediction);
    find("#difference").innerHTML = change(prediction, close);
    find("#band").textContent = format(lower) + " – " + format(upper);
} else {
    find("#next").textContent = "Tất cả các phiên đã mở cửa khi mô hình chạy xong.";
}
find("#quality").innerHTML = "Mô hình · " + model +
    "<br>MAE kiểm thử 10 phiên · " + format(mae) + " USD/oz";
find("#dubao .scroll tbody").innerHTML = forecast.map(([day, value, bottom, top], i) =>
    "<tr>" + [displayDate(day) + (i < late ? " · Đã mở khi chạy" : ""), format(value), change(value, close), format(bottom), format(top)]
        .map(cell => "<td>" + cell + "</td>").join("") + "</tr>").join("");

const selected = audit.rows.find(row => row.model === "Selected");
find("#audit-note").textContent = audit.origins
    ? audit.origins + " kỳ đủ 10 phiên · Loại " + audit.late +
        " dự báo trễ. Sai số tính theo USD/oz trên cùng mẫu của từng mô hình."
    : "Đang chờ kỳ dự báo đầu tiên có đủ 10 phiên thực tế.";
if (selected) {
    find("#audit-table").hidden = false;
    const labels = {Selected: "Mô hình được chọn từng kỳ"};
    find("#audit tbody").innerHTML = audit.rows
        .filter(row => row.model !== "PreviousClose")
        .map(row => {
            const cells = [labels[row.model] ?? row.model, row.n, format(row.mae),
                format(row.rmse), format(row.direction) + "%", format(row.baseline_mae)];
            return "<tr>" + cells.map(cell => "<td>" + cell + "</td>").join("") + "</tr>";
        }).join("");
    const difference = selected.mae_gain === 0 ? "bằng mức giữ giá" :
        (selected.mae_gain > 0 ? "thấp hơn" : "cao hơn") +
        " khi giữ giá đóng cửa " + format(Math.abs(selected.mae_gain)) + " USD/oz";
    find("#verdict").textContent = "MAE của mô hình được chọn từng kỳ " + difference +
        ". Chỉ tính các dự báo hoàn thành trước giờ mở cửa dự kiến.";
}

const canvas = find("canvas");
const tip = find("output");
const context = canvas.getContext("2d");
let period = 63;
let cursor = null;
function draw() {
    const past = prices.slice(-period).map(row => [row[0], row[4]]);
    const points = past.concat(forecast);
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const scale = window.devicePixelRatio;
    canvas.width = width * scale;
    canvas.height = height * scale;
    context.scale(scale, scale);
    const values = points.map(row => row[1]);
    const min = Math.min(...values);
    const max = Math.max(...values);
    const x = i => 6 + (width - 76) * i / (points.length - 1);
    const y = value => 16 + (height - 56) * (max - value) / (max - min || 1);
    context.font = "12px Arial";
    context.fillStyle = "#64748b";
    for (let i = 0; i <= 4; i++) {
        const value = min + i * (max - min) / 4;
        context.fillStyle = "#e6eaf0";
        context.fillRect(6, y(value), width - 76, 1);
        context.fillStyle = "#64748b";
        context.fillText(format(value), width - 63, y(value) + 4);
    }
    const count = width < 500 ? 3 : 6;
    for (let i = 0; i <= count; i++) {
        const index = Math.round(i * (points.length - 1) / count);
        context.fillText(displayDate(points[index][0]).slice(0, 5), x(index) - (i ? 15 : 5), height - 6);
    }
    const end = past.length - 1;
    context.beginPath();
    past.forEach((row, i) => context.lineTo(x(i), y(row[1])));
    context.lineWidth = 2.5;
    context.strokeStyle = "#c5840b";
    context.stroke();
    context.lineTo(x(end), height - 30);
    context.lineTo(x(0), height - 30);
    const fade = context.createLinearGradient(0, 0, 0, height);
    fade.addColorStop(0, "#f7bf505e");
    fade.addColorStop(1, "#f7bf5000");
    context.fillStyle = fade;
    context.fill();
    context.beginPath();
    context.moveTo(x(end), y(close));
    forecast.forEach((row, i) => context.lineTo(x(end + i + 1), y(row[1])));
    context.strokeStyle = "#386ed7";
    context.setLineDash([5, 3]);
    context.stroke();
    tip.hidden = cursor === null;
    const index = tip.hidden ? end : Math.max(0, Math.min(points.length - 1,
        Math.round((cursor - 6) / (width - 76) * (points.length - 1))));
    context.fillStyle = index > end ? "#386ed7" : "#c5840b";
    context.beginPath();
    context.arc(x(index), y(values[index]), 4, 0, 2 * Math.PI);
    context.fill();
    if (!tip.hidden) {
        tip.textContent = displayDate(points[index][0]) + (index > end ? " · Dự báo " : " · Đóng cửa ") +
            format(values[index]);
        tip.style.left = Math.max(0, Math.min(width - tip.offsetWidth, x(index) - 90)) + "px";
    }
}
function selectPeriod(value) {
    period = value;
    document.querySelectorAll("button").forEach(button =>
        button.setAttribute("aria-pressed", Number(button.value) === period));
    draw();
}
find("#periods").onclick = event => {
    if (event.target.matches("button")) selectPeriod(Number(event.target.value));
};
canvas.onpointermove = event => {
    cursor = event.offsetX;
    draw();
};
canvas.onpointerleave = () => {
    cursor = null;
    draw();
};
new ResizeObserver(draw).observe(canvas);
selectPeriod(period);

// Forecast explanations use the selected model's own inputs for each horizon.
const featureLabels = {
    gold_close: "Giá đóng cửa vàng", gold_open: "Giá mở cửa vàng",
    gold_high: "Giá vàng cao nhất", gold_low: "Giá vàng thấp nhất",
    gold_volume: "Khối lượng vàng", gold_silver_ratio: "Tỷ lệ giá vàng / bạc",
    gold_oil_ratio: "Tỷ lệ giá vàng / dầu WTI", gold_sp500_ratio: "Tỷ lệ vàng / S&P 500",
    gold_dxy_ratio: "Tỷ lệ vàng / DXY", oil_spread: "Chênh lệch Brent và WTI",
    real_yield: "Lợi suất thực Mỹ 10 năm", us_10y_yield: "Lợi suất Mỹ 10 năm",
    vix: "Chỉ số biến động VIX", dxy_close: "Chỉ số USD", silver_close: "Giá bạc",
    wti_oil_price: "Giá dầu WTI", brent_oil_price: "Giá dầu Brent", sp500_close: "S&P 500",
    economic_policy_uncertainty: "Bất định chính sách kinh tế Mỹ",
    epu_zscore_63d: "Z-score bất định chính sách · 63 phiên",
    cftc_open_interest: "Số hợp đồng mở", cftc_mm_net_pct_oi: "Vị thế ròng quỹ / hợp đồng mở (%)",
    cftc_producer_net_pct_oi: "Vị thế ròng nhà sản xuất (%)",
    cftc_swap_net_pct_oi: "Vị thế ròng nhóm hoán đổi (%)",
    cftc_mm_spread_pct_oi: "Vị thế chênh lệch của quỹ (%)",
    cftc_mm_net_change_pct_oi: "Thay đổi vị thế ròng quỹ (điểm %)",
    cftc_mm_net_zscore_52w: "Z-score vị thế quỹ · 52 báo cáo",
    cftc_positioning_age_days: "Số ngày từ báo cáo CFTC",
    gold_close_avg_ratio_prev_quarter_10d: "Giá bình quân 10 phiên / cùng kỳ quý trước",
    gold_close_avg_ratio_prev_year_10d: "Giá bình quân 10 phiên / cùng kỳ năm trước",
    gold_atr_pct_14d: "Biên độ thực trung bình 14 phiên (%)",
    gold_rsi_14d: "RSI vàng 14 phiên", ewma_vol_30d: "Biến động EWMA 30 phiên",
    days_to_year_end: "Số ngày đến cuối năm", year_progress: "Tỷ lệ năm đã qua",
    month_progress: "Tỷ lệ tháng đã qua", quarter_progress: "Tỷ lệ quý đã qua",
    month_to_date_return: "Lợi suất từ đầu tháng", quarter_to_date_return: "Lợi suất từ đầu quý",
    year_to_date_return: "Lợi suất từ đầu năm", gold_range_pct: "Biên độ giá (%)",
    gold_intraday_return_log: "Lợi suất log trong phiên",
    gold_overnight_gap_log: "Chênh lệch log qua đêm", gold_close_location: "Vị trí giá đóng cửa"
};
function featureTitle(key) {
    if (featureLabels[key]) return featureLabels[key];
    const lag = key.match(/^gold_open_lag_(\d+)$/);
    if (lag) return Number(lag[1]) ? "Giá mở cửa cách " + lag[1] + " phiên" : "Giá mở cửa phiên cuối";
    const cycle = key.match(/^(future_)?(month|year)_(sin|cos)$/);
    if (cycle) return "Chu kỳ " + (cycle[2] === "month" ? "tháng" : "năm") +
        (cycle[1] ? " dự báo" : "") + " (" + cycle[3] + ")";
    const metric = key.match(/^gold_(close|return)_(p\d+|rank|iqr|lower_bound|upper_bound|min|max|mean|volatility|skew|kurtosis)_(\d+)d$/);
    if (metric) {
        const terms = {rank:"Hạng phân vị",iqr:"Khoảng tứ phân vị",lower_bound:"Cận dưới",
            upper_bound:"Cận trên",min:"Mức thấp nhất",max:"Mức cao nhất",mean:"Trung bình",
            volatility:"Độ lệch chuẩn",skew:"Độ lệch phân phối",kurtosis:"Độ nhọn"};
        return (terms[metric[2]] ?? metric[2].toUpperCase()) +
            (metric[1] === "close" ? " giá đóng cửa" : " lợi suất log") + " · " + metric[3] + " phiên";
    }
    const same = key.match(/^same_(month|quarter)_(return|up_rate)_(\d+)d(?:_mean)?$/);
    if (same) return (same[2] === "return" ? "Lợi suất trung bình " : "Tỷ lệ tăng ") + same[3] +
        " phiên cùng " + (same[1] === "month" ? "tháng" : "quý") + " trong lịch sử";
    const prior = key.match(/^gold_(return_diff|volatility_ratio)_prev_(year|quarter)_10d$/);
    if (prior) return (prior[1] === "return_diff" ? "Chênh lệch lợi suất" : "Tỷ lệ biến động") +
        " 10 phiên so với " + (prior[2] === "year" ? "năm" : "quý") + " trước";
    const markets = {wti:"dầu WTI", brent:"dầu Brent", dxy:"DXY", silver:"bạc",
        vix:"VIX", sp500:"S&P 500", real_yield:"lợi suất thực", us_10y_yield:"lợi suất Mỹ 10 năm"};
    const peer = key.match(/^(?:gold_)?(.+)_(corr|change|return)_(\d+)d$/);
    if (peer && markets[peer[1]]) {
        const prefix = {corr:"Tương quan lợi suất vàng với ", change:"Thay đổi ", return:"Lợi suất "};
        return prefix[peer[2]] + markets[peer[1]] + " · " + peer[3] + " phiên";
    }
    const rolling = key.match(/^gold_(.+)_(\d+)d?$/);
    const terms = {
        log_return:"Lợi suất log", daily_return_lag:"Độ trễ lợi suất ngày",
        volume_zscore:"Z-score khối lượng", trend_slope:"Độ dốc log giá",
        price_to_mean:"Độ lệch giá so với bình quân", drawdown:"Mức giảm từ đỉnh",
        rebound:"Mức phục hồi từ đáy", up_rate:"Tỷ lệ phiên tăng", downside_risk:"Rủi ro giảm giá",
        close_avg:"Giá đóng cửa bình quân", pct_chg:"Thay đổi giá tương đối"
    };
    if (rolling && terms[rolling[1]]) return terms[rolling[1]] + " · " + rolling[2] + " phiên";
    return key.replaceAll("_", " ");
}
function measurement(key, value, delta = false) {
    if (value === null) return "—";
    const ratio = /^(gold_(drawdown|rebound|price_to_mean|up_rate|downside_risk|log_return|daily_return_lag|return_(p[0-9]+|min|max|mean|volatility|lower_bound|upper_bound|iqr))_|(wti|brent|silver|sp500|vix|dxy)_return_|(month|quarter|year)_to_date_return)/.test(key);
    const number = ratio ? value * 100 : value;
    const suffix = ratio ? (delta ? " điểm %" : "%") : "";
    return number.toLocaleString("vi-VN", {maximumFractionDigits: ratio ? 4 : 6}) + suffix;
}
const usd = n => (n > 0 ? "+" : "") + format(n);
const directionClass = n => n > 0 ? "up" : n < 0 ? "down" : "";
function showForecast(step) {
    const rows = market.drivers.filter(d => d.forecast_step === step);
    const [day, price, bottom, top] = forecast[step-1];
    const base = rows[0].base_usd;
    const impact = price - base;
    const max = Math.max(...rows.map(row => Math.abs(row.shap_usd)), 0.001);
    find("#reason-title").innerHTML = "<b>" + format(price) + " USD/oz</b> " + change(price, close) +
        " <span>so với giá đóng cửa · Khoảng 80% từ " + format(bottom) + " đến " + format(top) + "</span>";
    find("#attribution").textContent = model + " dự báo phiên " + displayDate(day) +
        " chênh " + usd(impact) + " USD/oz so với mức tham chiếu " + format(base) +
        " USD/oz khi dùng trung vị của 21 phiên trước.";
    const strongest = rows[0];
    if (Math.abs(strongest.shap_usd) >= 0.005) {
        const verb = strongest.shap_usd > 0 ? "tăng" : "giảm";
        find("#attribution").textContent += " " + featureTitle(strongest.feature) +
            " có tác động lớn nhất, làm " + verb + " mức dự báo " +
            format(Math.abs(strongest.shap_usd)) + " USD/oz theo ước tính SHAP.";
    }
    find("#drivers").innerHTML = rows.map(row => {
        const delta = row.previous === null || row.current === null ? null : row.current - row.previous;
        const width = 100 * Math.abs(row.shap_usd) / max;
        return '<div class="driver"><div class="driver-head"><b>' + featureTitle(row.feature) +
            '</b><b class="' + directionClass(row.shap_usd) + '">' + usd(row.shap_usd) +
            ' USD/oz</b></div><code>' + row.feature + '</code><div class="track"><div class="' +
            directionClass(row.shap_usd) + '" style="width:' + width + '%"></div></div>' +
            '<div class="readings"><span>Phiên trước <b>' + measurement(row.feature, row.previous) +
            '</b></span><span>Hiện tại <b>' + measurement(row.feature, row.current) +
            '</b></span><span>Thay đổi <b>' + (delta > 0 ? "+" : "") + measurement(row.feature, delta, true) +
            '</b></span><span>Trung vị 21 phiên <b>' + measurement(row.feature, row.median_21) + '</b></span></div></div>';
    }).join("");
    const rest = impact - rows.reduce((sum, row) => sum + row.shap_usd, 0);
    find("#formula").textContent = "Tổng tác động của 3 biến " + usd(impact-rest) +
        " USD/oz · Các biến còn lại " + usd(rest) + " USD/oz. Xếp hạng theo |SHAP|.";
    find("#session").value = String(step);
    document.querySelectorAll("#dubao tbody tr").forEach((row,i) =>
        row.classList.toggle("chosen",i === step-1));
}
if (market.drivers) {
    const selector = find("#session");
    forecast.forEach(([day],i) => selector.add(new Option(displayDate(day) +
        (i < late ? " · Đã mở khi chạy" : ""),i+1)));
    selector.onchange = () => showForecast(Number(selector.value));
    document.querySelectorAll("#dubao tbody tr").forEach((row,i) => {
        const button = document.createElement("button");
        button.textContent = row.cells[0].textContent;
        button.onclick = () => {
            showForecast(i+1);
            find("#reasons").scrollIntoView({block:"start"});
        };
        row.cells[0].replaceChildren(button);
    });
    const summary = market.summary;
    const labels = ["Cận dưới","P25","P50","P75","P90","P99","Cận trên"];
    find("#comparison").innerHTML = "Bình quân <b>" + format(summary.avg) +
        " USD/oz</b> · So với cùng kỳ quý trước " + change(summary.avg,summary.prior[0]) +
        " · So với cùng kỳ năm trước " + change(summary.avg,summary.prior[1]);
    find("#distribution").innerHTML = [summary.lower,...summary.quantiles,summary.upper]
        .map((amount,i) => "<div><label>" + labels[i] + "</label><b>" + format(amount) + "</b></div>").join("");
    const gap = market.test.mae - market.baseline;
    const verdict = gap > 0 ? "cao hơn" : "thấp hơn";
    find("#test-detail").textContent = "Cận theo quy tắc 1,5 × IQR. Kiểm thử 10 phiên gần nhất · MAE " +
        format(market.test.mae) + " USD/oz · MAE giữ giá " + format(market.baseline) +
        " USD/oz · RMSE " + format(market.test.rmse) + " USD/oz · Đúng hướng " +
        format(market.test.direction_pct) + "%. " + (gap === 0 ? "Hai mức MAE bằng nhau." :
        "Sai số tuyệt đối bình quân của " + model + " " + verdict + " cách giữ giá " +
        format(Math.abs(gap)) + " USD/oz.");
    find("#reasons").hidden = false;
    showForecast(late < forecast.length ? late+1 : 1);
}
