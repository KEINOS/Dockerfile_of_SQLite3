# METADATA
# title: Latest Alpine base for selected platform
# description: Compare provenance against the current Alpine index and the selected platform manifest.
# custom:
#   name: latest-alpine-platform
#   result_type: generic
#   not_compliant_title: Alpine base is not latest for selected platform
package docker.scout

import rego.v1

default pass := false

dependencies contains dependency if {
    att := oci.referrer("https://slsa.dev/provenance/v1")
    some dependency in att.statement.predicate.buildDefinition.resolvedDependencies
}

dependencies contains dependency if {
    att := oci.referrer("https://slsa.dev/provenance/v0.2")
    some dependency in att.statement.predicate.materials
}

alpine contains dependency if {
    some dependency in dependencies
    startswith(dependency.uri, "pkg:docker/alpine@latest?")
}

canonical(platform) := "linux/arm64" if {
    platform == "linux/arm64/v8"
}

canonical(platform) := platform if {
    platform != "linux/arm64/v8"
}

material_platform(dependency) := platform if {
    decoded := urlquery.decode(dependency.uri)
    matches := regex.find_all_string_submatch_n(`(?:[?]|&)platform=([^&]+)`, decoded, 1)
    platform := matches[0][1]
}

valid_material(dependency) if {
    platform := canonical(material_platform(dependency))
    dependency.digest.sha256 in data.config.digests_by_platform[platform]
}

invalid contains dependency if {
    some dependency in alpine
    not valid_material(dependency)
}

target_material contains dependency if {
    some dependency in alpine
    canonical(material_platform(dependency)) == data.config.platform
}

pass if {
    count(target_material) > 0
    count(invalid) == 0
}

violation contains {"message": "Alpine provenance must match the latest index or its selected-platform child digest."} if {
    not pass
}
