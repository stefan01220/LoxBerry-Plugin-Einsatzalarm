<?php
/* Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
 * Reicht Anfragen der Oberfläche als JSON an einsatzalarm.py weiter. Keine eigene Logik. */
require_once "loxberry_system.php";

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');

function ea_fail($status)
{
	http_response_code($status);
	echo '{"ok":false,"error":"ERR_SERVICE"}';
	exit;
}

// Die eigene Kopfzeile kann eine fremde Webseite nicht ohne Erlaubnis mitschicken.
if ($_SERVER['REQUEST_METHOD'] !== 'POST' || ($_SERVER['HTTP_X_EINSATZALARM'] ?? '') !== '1') {
	ea_fail(403);
}
$command = $_GET['cmd'] ?? '';
if (!is_string($command) || !in_array($command, ['config', 'status', 'save', 'classify', 'login', 'logout', 'drill', 'loxone', 'radio', 'presence', 'telegram'], true)) {
	ea_fail(400);
}
$body = file_get_contents('php://input', false, null, 0, 200000);

// Als Liste übergeben, damit keine Shell beteiligt ist. Das Kennwort geht nur über stdin.
$process = proc_open(
	['python3', LBPBINDIR . '/einsatzalarm.py', $command],
	[0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['file', '/dev/null', 'w']],
	$pipes
);
if (!is_resource($process)) {
	ea_fail(500);
}
fwrite($pipes[0], $body);
fclose($pipes[0]);
$answer = stream_get_contents($pipes[1]);
fclose($pipes[1]);
if (proc_close($process) !== 0 || $answer === '') {
	ea_fail(500);
}
echo $answer;
