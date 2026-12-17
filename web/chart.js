const find = selector => document.querySelector(selector);
const {prices, forecast, model, mae} = market;
const [date, openPrice, high, low, close] = prices.at(-1);
const [nextDate, prediction, lower, upper] = forecast[0];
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
find("#next").textContent = "Phiên dự kiến " + displayDate(nextDate);
find("#estimate").innerHTML = price(prediction);
find("#difference").innerHTML = change(prediction, close);
find("#band").textContent = format(lower) + " – " + format(upper);
find("#quality").innerHTML = "Mô hình · " + model +
    "<br>MAE kiểm thử 10 phiên · " + format(mae) + " USD/oz";
find("tbody").innerHTML = forecast.map(([day, value, bottom, top]) =>
    "<tr>" + [displayDate(day), format(value), change(value, close), format(bottom), format(top)]
        .map(cell => "<td>" + cell + "</td>").join("") + "</tr>").join("");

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
