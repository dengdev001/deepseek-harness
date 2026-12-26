# 独立的测试窗口，只接受随机标题，用来验证后台点击、字段填写、窗口截图以及 OCR。
param([string]$Title)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$form = New-Object Windows.Forms.Form
$form.Text = $Title
$form.Width = 570
$form.Height = 280
$label = New-Object Windows.Forms.Label
$label.Text = 'Invoice number 2048'
$label.AutoSize = $true
$label.Font = New-Object Drawing.Font('Segoe UI',18)
$label.Location = New-Object Drawing.Point(20,20)
$edit = New-Object Windows.Forms.TextBox
$edit.Name = 'invoiceNumber'
$edit.Text = '2048'
$edit.Location = New-Object Drawing.Point(24,85)
$button = New-Object Windows.Forms.Button
$button.Name = 'applyInvoice'
$button.Text = 'Apply'
$button.Location = New-Object Drawing.Point(24,135)
$button.Add_Click({ $label.Text = 'Saved ' + $edit.Text })
$form.Controls.AddRange(@($label,$edit,$button))
$form.Add_Shown({ [Console]::WriteLine("Fixture ready: " + $form.Text + " hwnd=" + $form.Handle) })
[void]$form.ShowDialog()
$form.Dispose()
