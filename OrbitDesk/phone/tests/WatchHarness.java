package com.local.orbitpet;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.JSONArray;
import org.json.JSONObject;

/** JVM to device-page integration. Not in the app. */
public final class WatchHarness {
    static void send(String value){System.out.print(value+"\n");System.out.flush();}
    public static void main(String[] args)throws Exception {
        Process page=new ProcessBuilder("node",args[0],args[1],args[2],args.length==4?args[3]:"standard")
            .redirectError(ProcessBuilder.Redirect.INHERIT).start();
        try{
            PrintWriter input=new PrintWriter(new OutputStreamWriter(page.getOutputStream(),StandardCharsets.UTF_8),true);
            BufferedReader output=new BufferedReader(new InputStreamReader(page.getInputStream(),StandardCharsets.UTF_8));
            class App implements Exchange.App {
                Exchange exchange;
                boolean ended;
                public void open()throws IOException{send("OPEN");}
                public void send(String message)throws IOException{
                    input.println(message);
                    String json=output.readLine();
                    if(json==null)throw new IOException("page failed");
                    try{
                        JSONArray packets=new JSONArray(json);
                        for(int i=0;i<packets.length();i++){
                            JSONObject doc=packets.getJSONObject(i);
                            Map<String,Object> fields=new HashMap<>();
                            for(Iterator<String> it=doc.keys();it.hasNext();){
                                String name=it.next();fields.put(name,doc.get(name));
                            }
                            String response=Wire.receipt(fields);if(response==null)throw new IOException("invalid ack");
                            WatchHarness.send(response);
                            ended=!exchange.observe(doc.getString("event"),doc.getInt("reason"),System.nanoTime()/1000000);
                        }
                    }catch(Exception e){throw new IOException(e);}
                }
            }
            App app=new App();app.exchange=new Exchange(app);
            while(!app.ended){
                String answer=app.exchange.accept(Wire.read(System.in),System.nanoTime()/1000000);
                if(answer!=null)send(answer);
            }
            input.close();
            if(!page.waitFor(2,java.util.concurrent.TimeUnit.SECONDS)||page.exitValue()!=0)throw new IOException("page exit");
        }finally{page.destroyForcibly();}
    }
}
