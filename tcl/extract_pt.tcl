# ==============================================================================
# Synopsys PrimeTime Timing & QoR Extraction Script
# Usage inside pt_shell:
#   set ::env(RUN_OUT_DIR) "data/runs/run_001"
#   set ::env(RUN_ID)      "run_001"
#   set ::env(GIT_COMMIT)  "a1b2c3d"
#   set ::env(RUN_STAGE)   "route"
#   source tcl/extract_pt.tcl
# ==============================================================================

proc _pt_get_env {name default_val} {
    if {[info exists ::env($name)] && $::env($name) ne ""} {
        return $::env($name)
    }
    return $default_val
}

proc _pt_csv_escape {val} {
    if {[string first "," $val] >= 0 || [string first "\"" $val] >= 0} {
        set escaped [string map {"\"" "\"\""} $val]
        return "\"$escaped\""
    }
    return $val
}

proc extract_pt_qor {{out_dir ""} {max_paths 2000} {nworst 1}} {
    if {$out_dir eq ""} {
        set out_dir [_pt_get_env "RUN_OUT_DIR" "data/runs/pt_run"]
    }
    set run_id     [_pt_get_env "RUN_ID" [file tail $out_dir]]
    set git_commit [_pt_get_env "GIT_COMMIT" "unknown"]
    set stage      [_pt_get_env "RUN_STAGE" "sta"]

    file mkdir $out_dir
    set csv_path  [file join $out_dir "paths.csv"]
    set json_path [file join $out_dir "summary.json"]

    set paths [get_timing_paths -delay_type max -max_paths $max_paths -nworst $nworst -slack_lesser_than 1000.0]

    set fp [open $csv_path "w"]
    puts $fp "startpoint,endpoint,path_group,clock_domain,logic_depth,wire_delay,cell_delay,slack"

    set wns 0.0
    set tns 0.0
    set fep 0
    set first_path 1
    set num_paths 0

    foreach_in_collection path $paths {
        incr num_paths
        set sp_name [get_object_name [get_attribute $path startpoint]]
        set ep_name [get_object_name [get_attribute $path endpoint]]
        set pgroup  [get_object_name [get_attribute $path path_group]]
        set ep_clk  [get_attribute $path endpoint_clock]
        set clk_dom [expr {$ep_clk ne "" ? [get_object_name $ep_clk] : "async"}]
        set slack   [get_attribute $path slack]

        set wire_delay 0.0
        set cell_delay 0.0
        set logic_depth 0
        set prev_arrival ""
        set prev_dir ""

        set pts [get_attribute $path points]
        foreach_in_collection pt $pts {
            set arrival [get_attribute $pt arrival]
            set obj     [get_attribute $pt object]
            set dir     ""
            catch {set dir [get_attribute $obj direction]}

            if {$prev_arrival ne "" && $arrival ne ""} {
                set incr [expr {$arrival - $prev_arrival}]
                if {$incr < 0.0} { set incr 0.0 }

                if {$prev_dir eq "out" && $dir eq "in"} {
                    set wire_delay [expr {$wire_delay + $incr}]
                } elseif {$prev_dir eq "in" && $dir eq "out"} {
                    set cell_delay [expr {$cell_delay + $incr}]
                    incr logic_depth
                }
            }
            set prev_arrival $arrival
            set prev_dir $dir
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
            [_pt_csv_escape $sp_name] \
            [_pt_csv_escape $ep_name] \
            [_pt_csv_escape $pgroup] \
            [_pt_csv_escape $clk_dom] \
            $logic_depth \
            [format "%.4f" $wire_delay] \
            [format "%.4f" $cell_delay] \
            [format "%.4f" $slack] \
        ] ","]
    }
    close $fp

    set total_area 0.0
    set cell_count 0
    catch {
        set cells [get_cells -hierarchical -filter "is_hierarchical == false"]
        set cell_count [sizeof_collection $cells]
        foreach_in_collection c $cells {
            set a [get_attribute -quiet $c area]
            if {$a ne ""} { set total_area [expr {$total_area + $a}] }
        }
    }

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

    puts "INFO: Exported $num_paths paths to $csv_path"
    puts "INFO: Exported QoR summary to $json_path"
}

if {![info exists ::env(NO_AUTO_RUN)]} {
    extract_pt_qor
}
