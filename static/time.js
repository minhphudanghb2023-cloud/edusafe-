/* EduSafe AI - Định dạng thời gian chuẩn (Giờ Hà Nội UTC+7) */
var HANOI_TIME_ZONE = 'Asia/Ho_Chi_Minh';
var THU = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy'];
var THU_SHORT = ['CN', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7'];

function parseHanoiTime(ts) {
    if (ts instanceof Date) return ts;
    if (typeof ts === 'string') {
        var value = ts.trim();
        var localTimestamp = value.match(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)$/);
        if (localTimestamp) return new Date(localTimestamp[1] + 'T' + localTimestamp[2] + '+07:00');
        return new Date(value);
    }
    return new Date(ts);
}

function isValidTime(d) {
    return !isNaN(d.getTime());
}

function fmtTime(ts) {
    if (!ts) return '';
    try {
        var d = parseHanoiTime(ts);
        if (!isValidTime(d)) return String(ts);
        var opts = { timeZone: HANOI_TIME_ZONE, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' };
        return d.toLocaleString('vi-VN', opts);
    } catch (e) { return String(ts); }
}
function fmtDate(ts) {
    if (!ts) return '';
    try {
        var d = parseHanoiTime(ts);
        if (!isValidTime(d)) return String(ts);
        var opts = { timeZone: HANOI_TIME_ZONE, day: '2-digit', month: '2-digit', year: 'numeric' };
        return d.toLocaleDateString('vi-VN', opts);
    } catch (e) { return String(ts); }
}
/* Hiển thị đầy đủ: "Thứ Bảy, 10/10/2026 • 15:49" */
function fmtFull(ts) {
    if (!ts) return '';
    try {
        var d = parseHanoiTime(ts);
        if (!isValidTime(d)) return String(ts);
        var weekday = new Intl.DateTimeFormat('en-US', { timeZone: HANOI_TIME_ZONE, weekday: 'short' }).format(d);
        var dayIndex = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(weekday);
        var date = new Intl.DateTimeFormat('en-GB', { timeZone: HANOI_TIME_ZONE, day: '2-digit', month: '2-digit', year: 'numeric' }).format(d);
        var time = new Intl.DateTimeFormat('en-GB', { timeZone: HANOI_TIME_ZONE, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(d);
        return THU[dayIndex] + ', ' + date + ' • ' + time;
    } catch (e) { return fmtTime(ts); }
}

function hanoiWeekdayLabels(count) {
    var parts = new Intl.DateTimeFormat('en-CA', {
        timeZone: HANOI_TIME_ZONE,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit'
    }).formatToParts(new Date());
    var values = {};
    parts.forEach(function (part) { values[part.type] = part.value; });
    var todayUtc = new Date(Date.UTC(Number(values.year), Number(values.month) - 1, Number(values.day)));
    return Array.from({ length: count }, function (_, index) {
        var day = new Date(todayUtc);
        day.setUTCDate(day.getUTCDate() - (count - index - 1));
        return THU_SHORT[day.getUTCDay()];
    });
}
