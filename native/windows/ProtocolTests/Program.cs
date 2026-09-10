using System.Security.Cryptography;
using System.Text.Json.Nodes;
using System.Runtime.InteropServices;
if(Marshal.SizeOf<JabReader.Context>()!=6188 || Marshal.OffsetOf<JabReader.Context>("index").ToInt32()!=6144)throw new Exception("JAB 64-bit IPC context ABI differs");
if(Marshal.SizeOf<JabReader.TextAttributes>()!=3644 || Marshal.OffsetOf<JabReader.TextAttributes>("full").ToInt32()!=1596)throw new Exception("JAB text-attribute ABI differs");
var value=new JsonObject{["z"]="你好\n😀",["a"]=new JsonArray(2,true,null)};
string expected="{\"a\":[2,true,null],\"z\":\"你好\\n😀\"}\n";
if(System.Text.Encoding.UTF8.GetString(Canonical.Bytes(value))!=expected)throw new Exception("canonical UTF8 mismatch");
try{Canonical.Bytes(new JsonObject{["x"]=1.2});throw new Exception("ambiguous float accepted");}catch(System.IO.InvalidDataException){}
try{Canonical.Keys(new JsonObject{["pass"]=true},"signed");throw new Exception("unknown key accepted");}catch(System.IO.InvalidDataException){}
var folder=Path.Combine(Path.GetTempPath(),"uios-protocol-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(folder);
try{
    int probeChecks=ProbePolicyTests.Run(folder);
    probeChecks += JabPolicyTests.Run() + MotionPolicyTests.Run() + PresentationTests.Run(folder) + JabTraceTests.Run(folder);
    foreach(var (color,text) in new[]{(0u,"#000000"),(0x00332211u,"#112233"),(0x00FFFFFFu,"#ffffff")}){
        if(SystemColorFacts.Hex(color)!=text)throw new Exception("COLORREF channel decoding differs");probeChecks++;
    }
    foreach(var duration in new[]{999,10001}) { try { new EventJournal(1,duration);throw new Exception("bad event budget accepted"); } catch(IOException){} probeChecks++; }
    try { new EventJournal(0,1000); throw new Exception("invalid event PID accepted"); } catch(IOException){} probeChecks++;
    var journal=new EventJournal(123,1000);
    journal.Add(0x8005,44,999,0,0,10,1,0);
    if(journal.Snapshot().Count!=0)throw new Exception("foreign focus attributed to product");probeChecks++;
    journal.Add(3,44,999,-4,0,10,uint.MaxValue,0);
    journal.Add(0x8005,55,123,-4,2,10,0,1);
    if(journal.Snapshot().Count!=2||journal.Snapshot()[1]!["sequence"]!.GetValue<int>()!=1)throw new Exception("event sequence differs");probeChecks++;
    var snapshot=journal.Snapshot();snapshot.Clear();if(journal.Snapshot().Count!=2)throw new Exception("journal snapshot mutable");probeChecks++;
    try { journal.Add(42,1,123,0,0,10,1,1);throw new Exception("unknown event accepted"); }catch(IOException){}probeChecks++;
    for(int i=2;i<=EventJournal.MaxEvents;i++)journal.Add(3,44,999,0,0,10,1,i);
    if(!journal.Overflow||journal.Snapshot().Count!=EventJournal.MaxEvents)throw new Exception("event budget failed");probeChecks++;
    var ioResult=ProbeIoSelfTest.Run(folder);probeChecks+=ioResult["checks_passed"]!.GetValue<int>();
    var package=Path.Combine(folder,"package");Directory.CreateDirectory(Path.Combine(package,"nested"));File.WriteAllText(Path.Combine(package,"nested","app.exe"),"fixture");
    if(!PackageFiles.List(package).SetEquals(new[]{"nested/app.exe"}))throw new Exception("package inventory differs");
    try{PackageFiles.List(package,1);throw new Exception("unbounded package enumeration");}catch(IOException){}
    var link=Path.Combine(package,"outside");Directory.CreateSymbolicLink(link,folder);
    try{PackageFiles.List(package);throw new Exception("reparse traversal accepted");}catch(IOException){}
    Directory.Delete(link);
    var path=Path.Combine(folder,"record.json");Canonical.SaveNew(path,value);
    try{Canonical.SaveNew(path,new JsonObject());throw new Exception("overwrote immutable file");}catch(IOException){}
    File.WriteAllText(path,"{\"a\":1,\"a\":2}");try{Canonical.Load(path);throw new Exception("duplicate key accepted");}catch(InvalidDataException){}
    using var rsa=RSA.Create(2048);var msg=Canonical.Bytes(new JsonObject{["purpose"]="protocol-test",["payload"]=value.DeepClone()});
    var sig=rsa.SignData(msg,HashAlgorithmName.SHA256,RSASignaturePadding.Pkcs1);var p=rsa.ExportParameters(false);
    var result=new JsonObject{["message_base64"]=Convert.ToBase64String(msg),["signature"]=Convert.ToHexString(sig).ToLowerInvariant(),["modulus_hex"]=Convert.ToHexString(p.Modulus!).ToLowerInvariant(),["exponent"]=65537,["checks_passed"]=10+probeChecks,["windows_os_tested"]=false};
    Console.WriteLine(result.ToJsonString());
}finally{Directory.Delete(folder,true);}
