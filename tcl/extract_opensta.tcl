# ==============================================================================
# OpenSTA Timing & QoR Extraction Script
# Usage inside OpenSTA:
#   set ::env(RUN_OUT_DIR) "data/runs/run_001"
#   set ::env(RUN_ID)      "run_001"
#   set ::env(GIT_COMMIT)  "a1b2c3d"
#   set ::env(RUN_STAGE)   "route"
#   source tcl/extract_opensta.tcl
# ==============================================================================

proc _get_env_or_default {name default_val} {
    if {[info exists ::env($name)] && $::env($name) ne ""} {
        return $::env($name)
    }
    return $default_val
}

proc _csv_escape {val} {
    if {[string first "," $val] >= 0 || [string first "\"" $val] >= 0} {
        set escaped [string map {"\"" "\"\""} $val]
        return "\"$escaped\""
    }
    return $val
}

proc extract_opensta_qor {{out_dir ""} {max_paths 2000} {nworst 1}} {
    if {$out_dir eq ""} {
        set out_dir [_get_env_or_default "RUN_OUT_DIR" "data/runs/opensta_run"]
    }
    set run_id     [_get_env_or_default "RUN_ID" [file tail $out_dir]]
    set git_commit [_get_env_or_default "GIT_COMMIT" "unknown"]
    set stage      [_get_env_or_default "RUN_STAGE" "sta"]
    set total_area [_get_env_or_default "TOTAL_AREA" "0.0"]

    file mkdir $out_dir
    set csv_path  [file join $out_dir "paths.csv"]
    set json_path [file join $out_dir "summary.json"]

    set paths [find_timing_paths -path_delay max -group_count $max_paths -endpoint_count $nworst -unique_paths_to_endpoint]

    set fp [open $csv_path "w"]
    puts $fp "startpoint,endpoint,path_group,clock_domain,logic_depth,wire_delay,cell_delay,slack"

    set wns 0.0
    set tns 0.0
    set fep 0
    set first_path 1

    foreach path $paths {
        set sp_name "UNKNOWN"
        set ep_name "UNKNOWN"
        set pgroup  "default"
        set clk_dom "async"
        set slack   0.0

        catch {set sp_name [get_full_name [$path startpoint]]}
        catch {set ep_name [get_full_name [$path endpoint]]}
        catch {set pgroup  [$path path_group]}
        catch {
            set ep_clk [$path endpoint_clock]
            if {$ep_clk ne "NULL" && $ep_clk ne ""} {
                set clk_dom [get_full_name $ep_clk]
            }
        }
        catch {set slack [$path slack]}

        if {$pgroup eq "" || $pgroup eq "NULL"} {
            set pgroup $clk_dom
        }

        # Walk timing points to split cell delay vs wire delay and count logic depth
        set wire_delay 0.0
        set cell_delay 0.0
        set logic_depth 0
        set prev_arrival ""
        set prev_pin_dir ""

        set pts {}
        catch {set pts [$path points]}

        foreach pt $pts {
            set arrival ""
            set pin ""
            set pin_dir ""
            catch {set arrival [$pt arrival]}
            catch {set pin [$pt pin]}
            if {$pin ne "" && $pin ne "NULL"} {
                catch {set pin_dir [get_property $pin direction]}
            }

            if {$prev_arrival ne "" && $arrival ne ""} {
                set incr [expr {$arrival - $prev_arrival}]
                if {$incr < 0.0} { set incr 0.0 }

                # Output -> Input transition corresponds to net (wire) arc
                # Input -> Output transition corresponds to cell arc
                if {$prev_pin_dir eq "output" && $pin_dir eq "input"} {
                    set wire_delay [expr {$wire_delay + $incr}]
                } elseif {$prev_pin_dir eq "input" && $pin_dir eq "output"} {
                    set cell_delay [expr {$cell_delay + $incr}]
                    incr logic_depth
                }
            }
            set prev_arrival $arrival
            set prev_pin_dir $pin_dir
        }

        if {$first_path || $slack < $wns} {
            set wns $slack
            set first_path 0
        }
        if {$slack < 0.0} {
            set tns [expr {$tns + $slack}]
            incr fep
        }

        puts $fp [join [list \
            [_csv_escape $sp_name] \
            [_csv_escape $ep_name] \
            [_csv_escape $pgroup] \
            [_csv_escape $clk_dom] \
            $logic_depth \
            [format "%.4f" $wire_delay] \
            [format "%.4f" $cell_delay] \
            [format "%.4f" $slack] \
        ] ","]
    }
    close $fp

    set cell_count 0
    catch {set cell_count [llength [get_cells -hierarchical *]]}
    set timestamp [clock format [clock seconds] -format "%Y-%m-%dT%H:%M:%S"]

    set jfp [open $json_path "w"]
    puts $jfp "{"
    puts $jfp "  \"run_id\": \"$run_id\","
    puts $jfp "  \"timestamp\": \"$timestamp\","
    puts $jfp "  \"git_commit\": \"$git_commit\","
    puts $jfp "  \"stage\": \"$stage\","
    puts $jfp "  \"wns\": [format "%.4f" $wns],"
    puts $jfp "  \"tns\": [format "%.4f" $tns],"
    puts $jfp "  \"fep\": $fep,"
    puts $jfp "  \"total_area\": [format "%.2f" $total_area],"
    puts $jfp "  \"cell_count\": $cell_count"
    puts $jfp "}"
    close $jfp

    puts "INFO: Exported [llength $paths] paths to $csv_path"
    puts "INFO: Exported QoR summary to $json_path"
}

if {![info exists ::env(NO_AUTO_RUN)]} {
    extract_opensta_qor
}
