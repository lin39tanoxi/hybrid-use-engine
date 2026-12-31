# Native WPF Desktop Test Fixture (ShowActivated=False / Focus-Isolated)
# Exposes native Windows UIA AutomationId + ValuePattern + InvokePattern for cross-desktop/web benchmarks.
Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase

[xml]$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        xmlns:automation="clr-namespace:System.Windows.Automation;assembly=PresentationCore"
        Title="HybridUse-WinFixture" Width="380" Height="170"
        Left="40" Top="40" ShowActivated="False" Topmost="False" ShowInTaskbar="False">
    <StackPanel Margin="14">
        <StackPanel Orientation="Horizontal" Margin="0,0,0,10">
            <TextBox x:Name="txtPayload" automation:AutomationProperties.AutomationId="txtPayload" Width="220" Height="26" Margin="0,0,8,0"/>
            <Button x:Name="btnConfirm" automation:AutomationProperties.AutomationId="btnConfirm" Content="Commit Sync" Width="100" Height="26"/>
        </StackPanel>
        <TextBlock x:Name="lblStatus" automation:AutomationProperties.AutomationId="lblStatus" Text="STATUS:IDLE" FontSize="13"/>
    </StackPanel>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader $xaml
$window = [Windows.Markup.XamlReader]::Load($reader)

$txt = $window.FindName("txtPayload")
$btn = $window.FindName("btnConfirm")
$lbl = $window.FindName("lblStatus")

$btn.Add_Click({
    $lbl.Text = "STATUS:SYNCED:" + $txt.Text
})

# Auto-close watchdog (60s max) so tests never leak processes
$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromSeconds(60)
$timer.Add_Tick({ $window.Close() })
$timer.Start()

$null = $window.ShowDialog()
