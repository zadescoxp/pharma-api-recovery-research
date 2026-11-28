// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title MedicineLifecycleLedger
/// @notice Tamper-evident lifecycle log for expired-medicine reuse decisions.
/// @dev Only hashes, aggregate quantities, stages, actors and timestamps are
///      stored on chain. The full shared record remains in controlled off-chain
///      storage and can be verified against the emitted record hash.
contract MedicineLifecycleLedger {
    enum Stage {
        None,
        Collected,
        Identified,
        Gated,
        Tested,
        Recovered,
        Dispatched,
        Disposed
    }

    struct RecordState {
        Stage stage;
        uint64 updatedAt;
        uint32 eventCount;
        uint32 unitsCollected;
        uint32 unitsTested;
        uint32 unitsRecovered;
        uint32 unitsLeft;
        bytes32 latestRecordHash;
    }

    bytes32 public constant DEFAULT_ADMIN_ROLE = bytes32(0);
    bytes32 public constant COLLECTOR_ROLE = keccak256("COLLECTOR_ROLE");
    bytes32 public constant IDENTIFIER_ROLE = keccak256("IDENTIFIER_ROLE");
    bytes32 public constant ASSESSOR_ROLE = keccak256("ASSESSOR_ROLE");
    bytes32 public constant LAB_ROLE = keccak256("LAB_ROLE");
    bytes32 public constant DISPATCHER_ROLE = keccak256("DISPATCHER_ROLE");
    bytes32 public constant DISPOSER_ROLE = keccak256("DISPOSER_ROLE");

    uint256 public constant MAX_BATCH_SIZE = 100;

    mapping(bytes32 recordIdHash => RecordState) private records;
    mapping(bytes32 role => mapping(address account => bool)) private roles;

    error AccessDenied(bytes32 role, address account);
    error EmptyHash();
    error InvalidBatchLength();
    error InvalidQuantity();
    error InvalidTransition(Stage from, Stage to);
    error ZeroAddress();

    event RoleUpdated(
        bytes32 indexed role,
        address indexed account,
        bool enabled,
        address indexed admin
    );

    event LifecycleEvent(
        bytes32 indexed recordIdHash,
        Stage indexed stage,
        bytes32 indexed recordHash,
        address actor,
        uint64 timestamp,
        uint32 unitsCollected,
        uint32 unitsTested,
        uint32 unitsRecovered,
        uint32 unitsLeft,
        uint32 sequence
    );

    constructor() {
        roles[DEFAULT_ADMIN_ROLE][msg.sender] = true;
        emit RoleUpdated(DEFAULT_ADMIN_ROLE, msg.sender, true, msg.sender);
    }

    modifier onlyRole(bytes32 role) {
        if (!roles[role][msg.sender]) {
            revert AccessDenied(role, msg.sender);
        }
        _;
    }

    function hasRole(bytes32 role, address account) external view returns (bool) {
        return roles[role][account];
    }

    function setRole(
        bytes32 role,
        address account,
        bool enabled
    ) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (account == address(0)) revert ZeroAddress();
        roles[role][account] = enabled;
        emit RoleUpdated(role, account, enabled, msg.sender);
    }

    function getRecord(
        bytes32 recordIdHash
    ) external view returns (RecordState memory) {
        return records[recordIdHash];
    }

    function roleForStage(Stage stage) public pure returns (bytes32) {
        if (stage == Stage.Collected) return COLLECTOR_ROLE;
        if (stage == Stage.Identified) return IDENTIFIER_ROLE;
        if (stage == Stage.Gated) return ASSESSOR_ROLE;
        if (stage == Stage.Tested || stage == Stage.Recovered) return LAB_ROLE;
        if (stage == Stage.Dispatched) return DISPATCHER_ROLE;
        if (stage == Stage.Disposed) return DISPOSER_ROLE;
        return bytes32(0);
    }

    function appendEvent(
        bytes32 recordIdHash,
        Stage stage,
        bytes32 recordHash,
        uint32 unitsCollected,
        uint32 unitsTested,
        uint32 unitsRecovered,
        uint32 unitsLeft
    ) external {
        bytes32 requiredRole = roleForStage(stage);
        if (requiredRole == bytes32(0) || !roles[requiredRole][msg.sender]) {
            revert AccessDenied(requiredRole, msg.sender);
        }

        _appendEvent(
            recordIdHash,
            stage,
            recordHash,
            unitsCollected,
            unitsTested,
            unitsRecovered,
            unitsLeft
        );
    }

    /// @notice Efficiently registers independent collection records for a
    ///         high-volume intake site. Each record still emits its own event.
    function collectBatch(
        bytes32[] calldata recordIdHashes,
        bytes32[] calldata recordHashes,
        uint32[] calldata unitsCollected
    ) external onlyRole(COLLECTOR_ROLE) {
        uint256 length = recordIdHashes.length;
        if (
            length == 0 ||
            length > MAX_BATCH_SIZE ||
            recordHashes.length != length ||
            unitsCollected.length != length
        ) revert InvalidBatchLength();

        for (uint256 index = 0; index < length; ++index) {
            _appendEvent(
                recordIdHashes[index],
                Stage.Collected,
                recordHashes[index],
                unitsCollected[index],
                0,
                0,
                unitsCollected[index]
            );
        }
    }

    function _appendEvent(
        bytes32 recordIdHash,
        Stage stage,
        bytes32 recordHash,
        uint32 unitsCollected,
        uint32 unitsTested,
        uint32 unitsRecovered,
        uint32 unitsLeft
    ) private {
        if (recordIdHash == bytes32(0) || recordHash == bytes32(0)) {
            revert EmptyHash();
        }

        RecordState storage current = records[recordIdHash];
        if (!_isValidTransition(current.stage, stage)) {
            revert InvalidTransition(current.stage, stage);
        }

        if (
            unitsCollected == 0 ||
            unitsTested > unitsCollected ||
            unitsRecovered > unitsCollected ||
            unitsLeft > unitsCollected ||
            uint256(unitsTested) + unitsRecovered + unitsLeft > unitsCollected
        ) revert InvalidQuantity();

        if (
            current.stage != Stage.None &&
            current.unitsCollected != unitsCollected
        ) revert InvalidQuantity();

        if (
            current.stage != Stage.None &&
            (unitsTested < current.unitsTested ||
                unitsRecovered < current.unitsRecovered ||
                unitsLeft > current.unitsLeft)
        ) revert InvalidQuantity();

        uint32 nextSequence = current.eventCount + 1;
        current.stage = stage;
        current.updatedAt = uint64(block.timestamp);
        current.eventCount = nextSequence;
        current.unitsCollected = unitsCollected;
        current.unitsTested = unitsTested;
        current.unitsRecovered = unitsRecovered;
        current.unitsLeft = unitsLeft;
        current.latestRecordHash = recordHash;

        emit LifecycleEvent(
            recordIdHash,
            stage,
            recordHash,
            msg.sender,
            uint64(block.timestamp),
            unitsCollected,
            unitsTested,
            unitsRecovered,
            unitsLeft,
            nextSequence
        );
    }

    function _isValidTransition(
        Stage from,
        Stage to
    ) private pure returns (bool) {
        if (from == Stage.None) return to == Stage.Collected;
        if (from == Stage.Collected) return to == Stage.Identified;
        if (from == Stage.Identified) return to == Stage.Gated;
        if (from == Stage.Gated) {
            return to == Stage.Tested || to == Stage.Disposed;
        }
        if (from == Stage.Tested) {
            return to == Stage.Recovered || to == Stage.Disposed;
        }
        if (from == Stage.Recovered) {
            return to == Stage.Dispatched || to == Stage.Disposed;
        }
        return false;
    }
}
