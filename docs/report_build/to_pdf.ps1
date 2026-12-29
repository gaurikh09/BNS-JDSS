$ErrorActionPreference = 'Stop'
$docx = "e:\sem5\bns-jdss\docs\BNS-JDSS_Project_Report.docx"
$pdf  = "e:\sem5\bns-jdss\docs\BNS-JDSS_Project_Report.pdf"
try {
    $word = New-Object -ComObject Word.Application
} catch {
    "NO_WORD"
    exit 0
}
$word.Visible = $false
$d = $word.Documents.Open($docx)
$d.Fields.Update() | Out-Null
foreach ($t in $d.TablesOfContents) { $t.Update() }
$d.Save()
$d.ExportAsFixedFormat($pdf, 17)
$pages = $d.ComputeStatistics(2)
$d.Close()
$word.Quit()
"OK pages=$pages"
