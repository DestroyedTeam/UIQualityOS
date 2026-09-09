using System.Security.Cryptography;
using System.Text.Json.Nodes;
var value=new JsonObject{["z"]="你好\n😀",["a"]=new JsonArray(2,true,null)};
string expected="{\"a\":[2,true,null],\"z\":\"你好\\n😀\"}\n";
if(System.Text.Encoding.UTF8.GetString(Canonical.Bytes(value))!=expected)throw new Exception("canonical UTF8 mismatch");
try{Canonical.Bytes(new JsonObject{["x"]=1.2});throw new Exception("ambiguous float accepted");}catch(System.IO.InvalidDataException){}
try{Canonical.Keys(new JsonObject{["pass"]=true},"signed");throw new Exception("unknown key accepted");}catch(System.IO.InvalidDataException){}
var folder=Path.Combine(Path.GetTempPath(),"uios-protocol-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(folder);
try{
    var path=Path.Combine(folder,"record.json");Canonical.SaveNew(path,value);
    try{Canonical.SaveNew(path,new JsonObject());throw new Exception("overwrote immutable file");}catch(IOException){}
    File.WriteAllText(path,"{\"a\":1,\"a\":2}");try{Canonical.Load(path);throw new Exception("duplicate key accepted");}catch(InvalidDataException){}
    using var rsa=RSA.Create(2048);var msg=Canonical.Bytes(new JsonObject{["purpose"]="protocol-test",["payload"]=value.DeepClone()});
    var sig=rsa.SignData(msg,HashAlgorithmName.SHA256,RSASignaturePadding.Pkcs1);var p=rsa.ExportParameters(false);
    var result=new JsonObject{["message_base64"]=Convert.ToBase64String(msg),["signature"]=Convert.ToHexString(sig).ToLowerInvariant(),["modulus_hex"]=Convert.ToHexString(p.Modulus!).ToLowerInvariant(),["exponent"]=65537,["checks_passed"]=5,["windows_os_tested"]=false};
    Console.WriteLine(result.ToJsonString());
}finally{Directory.Delete(folder,true);}
