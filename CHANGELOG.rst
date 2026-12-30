^^^^^^^^^
Changelog
^^^^^^^^^

2.5.0 (2026-12-30)
------------------
* feat(build): use a package cache for apt and pip when one is reachable (#68)
* fix(scripts): resolve repositories that use SHA-256 object names (#71)
* fix(shell): stop cb from replacing the shell (#69)
* fix(deps): bump library/ros from `a18afd4` to `c9216ad` in /docker (#70)

2.4.0 (2026-12-17)
------------------
* feat(middleware): add rmw_zenoh_cpp as an opt-in middleware (#63)
* fix(cyclonedds): use multicast for discovery only (#66)
* fix(deps): bump library/ros from `a18afd4` to `a18afd4` in /docker (#64)

2.3.0 (2026-12-03)
------------------
* fix(cyclonedds): request an 8 MB socket receive buffer (#60)

2.2.0 (2026-11-28)
------------------
* feat: copy ros2 launch and ros2 run output to the host journal (#52)
* fix(deps): bump library/ros from `d9f14e8` to `a18afd4` in /docker (#59)
* fix(workspace): record and do not publish failed dependency installs (#57)

2.1.2 (2026-11-19)
------------------
* ci(images): build base and nightly images for jazzy only (#56)

2.1.1 (2026-11-19)
------------------
* fix(workspace): look up the base image digest without registry mirrors (#53)
* fix(deps): bump library/ros from `d9bcf2e` to `d9f14e8` in /docker (#51)

2.1.0 (2026-11-18)
------------------
* feat(workspace): read a per-distro repos list when present (#49)

2.0.0 (2026-11-17)
------------------
* feat(factory)!: build only the repositories the root depends on (#43)
* fix(workspace): bind-mount sources into the colcon builds (#47)
* fix(factory): retry git fetches and tolerate a failed badge upload (#46)
* docs(factory): convert expand_repos.py docstrings to Sphinx style (#44)

1.5.1 (2026-11-10)
------------------
* fix(deps): keep the underlay visible to rosdep under sudo (#41)

1.5.0 (2026-11-10)
------------------
* feat(prune): share image pruning as a composite action (#39)

1.4.0 (2026-11-09)
------------------
* fix(factory): read the private-repo token from CI_PAT (#37)

1.3.1 (2026-11-06)
------------------
* fix(factory): key ci images on file content (#34)

1.3.0 (2026-11-05)
------------------
* feat(factory): prune nightly dev and runtime images after 7 days (#32)
* feat(factory): offer the image build as a composite action (#31)

1.2.0 (2026-11-05)
------------------
* feat(factory): build multi-arch workspace images on a shared ci layer (#29)
* feat(factory): release the dev image with the runtime image (#25)

1.1.0 (2026-11-04)
------------------
* feat(factory): name workspace images for customers (#23)

1.0.4 (2026-11-04)
------------------
* fix(factory): create the release without the gh CLI (#21)

1.0.3 (2026-11-03)
------------------
* fix(factory): push the dev image straight from BuildKit (#19)

1.0.2 (2026-11-03)
------------------
* fix(factory): make GH_PAT optional in nightly and release workflows (#17)

1.0.1 (2026-11-03)
------------------
* fix(factory): default the runners to ubuntu-latest (#15)

1.0.0 (2026-11-03)
------------------
* feat(factory)!: build product images from this repository (#13)

0.1.1 (2026-11-02)
------------------
* fix(ci): skip the Actions cache on releases and tolerate failed cache writes (#11)

0.1.0 (2026-11-02)
------------------
* feat: multi-arch ROS 2 base and dev images (#1)
* Initial commit
