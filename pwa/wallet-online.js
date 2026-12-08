"use strict";
const $=id=>document.getElementById(id);
const enc=new TextEncoder();
const hex=bytes=>Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,"0")).join("");
const b64=bytes=>btoa(String.fromCharCode(...new Uint8Array(bytes)));
const bytes=value=>Uint8Array.from(atob(value),c=>c.charCodeAt(0));
const iterations=600000;
async function derive(password,salt){
 const material=await crypto.subtle.importKey("raw",enc.encode(password),"PBKDF2",false,["deriveKey"]);
 return crypto.subtle.deriveKey({name:"PBKDF2",hash:"SHA-256",salt,iterations},material,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
}
$("copy-address").onclick=async()=>{
 const a=$("address").value.trim();
 if(!/^[0-9a-f]{64}$/.test(a)){ $("notice").textContent="Alamat harus 64 karakter hex lowercase.";return; }
 try{await navigator.clipboard.writeText(a);$("notice").textContent="Alamat disalin.";}catch{$("address").select();}
};
$("create").onclick=async()=>{
 const password=$("password").value;
 if(password.length<12||password!==$("confirm").value){$("notice").textContent="Kata sandi minimal 12 karakter dan harus sama.";return;}
 $("create").disabled=true;let plain;
 try{
  const pair=await crypto.subtle.generateKey({name:"Ed25519"},true,["sign","verify"]);
  const address=hex(await crypto.subtle.exportKey("raw",pair.publicKey));
  plain=new Uint8Array(await crypto.subtle.exportKey("pkcs8",pair.privateKey));
  const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
  const key=await derive(password,salt);
  const ciphertext=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:enc.encode(address)},key,plain);
  const backup={format:"MAXSAVE-WEB-WALLET-1",address,iterations,salt:b64(salt),iv:b64(iv),ciphertext:b64(ciphertext)};
  const url=URL.createObjectURL(new Blob([JSON.stringify(backup)],{type:"application/json"}));
  const a=document.createElement("a");a.href=url;a.download="maxsave-wallet-"+address.slice(0,12)+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  $("address").value=address;$("notice").textContent="Cadangan JSON dibuat. Simpan file dan kata sandi untuk membuka alamat ini kembali di browser.";
 }catch(e){$("notice").textContent="Gagal membuat wallet. Browser perlu mendukung WebCrypto Ed25519: "+e.message;}
 finally{if(plain)plain.fill(0);$("password").value="";$("confirm").value="";$("create").disabled=false;}
};
$("restore").onclick=async()=>{
 const file=$("backup").files[0];let plain;
 if(!file||file.size>16384){$("restore-notice").textContent="Pilih file cadangan JSON yang valid.";return;}
 $("restore").disabled=true;
 try{
  const b=JSON.parse(await file.text());
  if(b.format!=="MAXSAVE-WEB-WALLET-1"||b.iterations!==iterations||!/^[0-9a-f]{64}$/.test(b.address)||bytes(b.salt).length!==16||bytes(b.iv).length!==12)throw Error("format tidak valid");
  const key=await derive($("unlock-password").value,bytes(b.salt));
  plain=new Uint8Array(await crypto.subtle.decrypt({name:"AES-GCM",iv:bytes(b.iv),additionalData:enc.encode(b.address)},key,bytes(b.ciphertext)));
  const privateKey=await crypto.subtle.importKey("pkcs8",plain,{name:"Ed25519"},true,["sign"]);
  const jwk=await crypto.subtle.exportKey("jwk",privateKey);
  const publicBytes=bytes(jwk.x.replace(/-/g,"+").replace(/_/g,"/")+"=".repeat((4-jwk.x.length%4)%4));
  if(hex(publicBytes)!==b.address)throw Error("alamat tidak cocok");
  $("address").value=b.address;$("restore-notice").textContent="Cadangan berhasil diverifikasi. Alamat siap disalin.";
 }catch{$("restore-notice").textContent="Cadangan tidak valid, browser tidak mendukung Ed25519, atau kata sandi salah.";}
 finally{if(plain)plain.fill(0);$("unlock-password").value="";$("restore").disabled=false;}
};
