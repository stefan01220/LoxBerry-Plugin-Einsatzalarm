<?php
/* Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder */
require_once "loxberry_system.php";
require_once "loxberry_web.php";

$lang = LBSystem::lblanguage() === 'de' ? 'de' : 'en';
$texts = json_decode(file_get_contents(LBPTEMPLATEDIR . "/lang/$lang.json"), true);
$data = json_encode(
	['lang' => $lang, 'texts' => $texts, 'log' => '/admin/system/tools/logfile.cgi?logfile=plugins/' . LBPPLUGINDIR . '/einsatzalarm.log&header=html&format=template'],
	JSON_HEX_TAG | JSON_HEX_AMP | JSON_UNESCAPED_UNICODE
);
$version = max(filemtime(__DIR__ . '/app.js'), filemtime(__DIR__ . '/style.css'));

LBWeb::lbheader($texts['TITLE'], "", "", true);
?>
<link rel="stylesheet" href="style.css?v=<?= $version ?>">
<div id="ea" data-role="none"></div>
<script type="application/json" id="ea-data"><?= $data ?></script>
<script src="app.js?v=<?= $version ?>"></script>
<?php
LBWeb::lbfooter();
