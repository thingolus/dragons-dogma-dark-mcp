// Stage-table and DTI research export for the map editor plan (M5/M6).
// Read-only against the analyzed database; writes one bounded JSON file.
// MIT, Thingolus.
// @category DDDA
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.data.StringDataInstance;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import ghidra.program.model.address.Address;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

public class StageResearch extends GhidraScript {
    private String quote(String value) {
        StringBuilder out = new StringBuilder("\"");
        for (char c : value.toCharArray()) {
            if (c == '"' || c == '\\') out.append('\\').append(c);
            else if (c < 32) out.append(String.format("\\u%04x", (int) c));
            else out.append(c);
        }
        return out.append('"').toString();
    }

    private String refs(Address target, int limit) {
        List<String> rows = new ArrayList<>();
        ReferenceIterator incoming = currentProgram.getReferenceManager().getReferencesTo(target);
        boolean truncated = false;
        while (incoming.hasNext()) {
            Reference ref = incoming.next();
            if (rows.size() >= limit) { truncated = true; break; }
            Function owner = getFunctionContaining(ref.getFromAddress());
            rows.add("{\"from\":" + quote(ref.getFromAddress().toString())
                + ",\"type\":" + quote(ref.getReferenceType().toString())
                + ",\"function\":" + (owner == null ? "null" : quote(owner.getName()))
                + ",\"function_entry\":" + (owner == null ? "null" : quote(owner.getEntryPoint().toString()))
                + "}");
        }
        return "{\"truncated\":" + truncated + ",\"refs\":[" + String.join(",", rows) + "]}";
    }

    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 2) throw new IllegalArgumentException("expected-hash and output path required");
        String hash = currentProgram.getExecutableSHA256();
        if (hash == null || !hash.equalsIgnoreCase(args[0])) throw new IllegalStateException("hash mismatch");

        int stageStrings = 0;
        long stageMin = Long.MAX_VALUE, stageMax = 0;
        List<String> sampleRows = new ArrayList<>();
        Map<String, Address> classStrings = new LinkedHashMap<>();
        String[] wanted = {"rNavigationMesh", "rCollision", "rLayoutGroupParamList", "rAIWayPoint",
                           "rScheduler", "rLayout", "rStageList", "rAreaInfo", "rStartPos", "rZone",
                           "rAreaHitLayout", "sStage", "cStage"};
        String[] samples = {"rom\\stage\\stage700\\stage700", "rom\\stage\\stage100\\stage100",
                            "rom\\stage\\stage443\\stage443", "stage\\stage%03d", "st%03d"};

        DataIterator it = currentProgram.getListing().getDefinedData(true);
        List<String> formatLike = new ArrayList<>();
        while (it.hasNext() && !monitor.isCancelled()) {
            Data data = it.next();
            String value = StringDataInstance.getStringDataInstance(data).getStringValue();
            if (value == null) continue;
            if (value.contains("rom\\stage")) {
                stageStrings++;
                long offset = data.getAddress().getOffset();
                if (offset < stageMin) stageMin = offset;
                if (offset > stageMax) stageMax = offset;
            }
            if (value.contains("%03d") && (value.contains("stage") || value.contains("st")))
                if (formatLike.size() < 40)
                    formatLike.add("{\"address\":" + quote(data.getAddress().toString()) + ",\"value\":" + quote(value) + "}");
            for (String want : wanted)
                if (value.equals(want) && !classStrings.containsKey(want))
                    classStrings.put(want, data.getAddress());
            for (String want : samples)
                if (value.startsWith(want) && sampleRows.size() < 24)
                    sampleRows.add("{\"address\":" + quote(data.getAddress().toString())
                        + ",\"value\":" + quote(value) + ",\"xrefs\":" + refs(data.getAddress(), 12) + "}");
        }

        List<String> classRows = new ArrayList<>();
        DecompInterface decomp = new DecompInterface();
        try {
            if (!decomp.openProgram(currentProgram)) throw new IllegalStateException("decompiler failed");
            for (Map.Entry<String, Address> entry : classStrings.entrySet()) {
                String xrefJson = refs(entry.getValue(), 8);
                String code = "null";
                ReferenceIterator incoming = currentProgram.getReferenceManager().getReferencesTo(entry.getValue());
                while (incoming.hasNext()) {
                    Function owner = getFunctionContaining(incoming.next().getFromAddress());
                    if (owner == null) continue;
                    DecompileResults result = decomp.decompileFunction(owner, 30, monitor);
                    if (result.decompileCompleted()) {
                        String c = result.getDecompiledFunction().getC();
                        if (c.length() > 20000) c = c.substring(0, 20000);
                        code = quote(c);
                    }
                    break;
                }
                classRows.add("{\"class\":" + quote(entry.getKey())
                    + ",\"string_address\":" + quote(entry.getValue().toString())
                    + ",\"xrefs\":" + xrefJson + ",\"first_function_decompiled\":" + code + "}");
            }
        } finally { decomp.dispose(); }

        String json = "{\"success\":true,\"game_sha256\":" + quote(hash.toLowerCase())
            + ",\"stage_path_strings\":" + stageStrings
            + ",\"stage_string_region\":[" + quote(Long.toHexString(stageMin)) + "," + quote(Long.toHexString(stageMax)) + "]"
            + ",\"format_strings\":[" + String.join(",", formatLike) + "]"
            + ",\"sampled_stage_strings\":[" + String.join(",", sampleRows) + "]"
            + ",\"class_strings\":[" + String.join(",", classRows) + "]}";
        Files.writeString(Path.of(args[1]), json, StandardCharsets.UTF_8);
        println("StageResearch complete: " + stageStrings + " stage strings");
    }
}
