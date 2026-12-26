using UnityEngine;

namespace AnimeStudio
{
    /// <summary>
    /// Interactive Playable Game Controller for Episode 2 Mall Scene.
    /// Automatically inactive during batchmode / offline video rendering (`previews`/`review`/`full`).
    /// Active in interactive `playable` mode:
    ///   - TAB   : Cycle camera modes -> Cutscene -> First-Person Free-Roam -> Third-Person Character Control
    ///   - WASD  : Move around the 1F & 2F mall (Shift to sprint, Q/E elevation in Free-Roam)
    ///   - Mouse : Look / orbit around your playable character
    ///   - SPACE : Pause / Resume cutscene timeline
    /// </summary>
    public sealed class PlayableMallController : MonoBehaviour
    {
        public enum ViewMode { Cutscene, FirstPerson, ThirdPerson }

        public HybridPlaybackPlayer player;
        public Camera mainCamera;
        public string playableCharacterName = "Crowd_Anby_Root";
        public float walkSpeed = 3.2f;
        public float sprintMultiplier = 2.0f;
        public float mouseSensitivity = 2.2f;
        public float thirdPersonDist = 2.6f;
        public float thirdPersonHeight = 1.45f;

        private ViewMode m_Mode = ViewMode.Cutscene;
        private float m_Yaw;
        private float m_Pitch = 14f;
        private Vector3 m_ExplorerPos = new Vector3(-3.0f, 1.55f, -2.5f);

        private GameObject m_PlayerChar;
        private Vector3 m_CharPos = new Vector3(-2.5f, 0.0f, -1.8f);
        private float m_CharYaw;
        private bool m_CharPositioned;

        private void Start()
        {
            if (player == null) player = FindFirstObjectByType<HybridPlaybackPlayer>();
            if (mainCamera == null && player != null) mainCamera = player.renderCamera;
            if (player != null && !string.Equals(player.mode, "playable", System.StringComparison.OrdinalIgnoreCase))
            {
                enabled = false;
                return;
            }
            Debug.Log("[PlayableMallController] Interactive Playable Mode active! Press TAB to cycle Cutscene -> 1st-Person -> 3rd-Person Character, SPACE to Pause/Resume.");
        }

        private void Update()
        {
            if (player == null || mainCamera == null) return;

            if (Input.GetKeyDown(KeyCode.Tab))
            {
                m_Mode = (ViewMode)(((int)m_Mode + 1) % 3);
                bool externalCam = (m_Mode != ViewMode.Cutscene);
                player.overrideCameraExternally = externalCam;

                if (m_Mode == ViewMode.FirstPerson)
                {
                    m_ExplorerPos = mainCamera.transform.position;
                    Vector3 eul = mainCamera.transform.eulerAngles;
                    m_Yaw = eul.y;
                    m_Pitch = eul.x > 180f ? eul.x - 360f : eul.x;
                    Cursor.lockState = CursorLockMode.Locked;
                    Cursor.visible = false;
                    Debug.Log("[PlayableMallController] Mode: First-Person Free-Roam");
                }
                else if (m_Mode == ViewMode.ThirdPerson)
                {
                    if (m_PlayerChar == null && player.characterRoots != null)
                    {
                        foreach (var go in player.characterRoots)
                        {
                            if (go != null && string.Equals(go.name, playableCharacterName, System.StringComparison.OrdinalIgnoreCase))
                            {
                                m_PlayerChar = go;
                                break;
                            }
                        }
                        if (m_PlayerChar == null && player.characterRoots.Count > 0)
                            m_PlayerChar = player.characterRoots[0];
                    }
                    if (!m_CharPositioned)
                    {
                        m_CharPos = new Vector3(-2.5f, 0.0f, -1.8f);
                        m_CharPositioned = true;
                    }
                    if (m_PlayerChar != null) m_PlayerChar.SetActive(true);
                    m_Pitch = 14f;
                    Cursor.lockState = CursorLockMode.Locked;
                    Cursor.visible = false;
                    Debug.Log($"[PlayableMallController] Mode: Third-Person Character ({(m_PlayerChar != null ? m_PlayerChar.name : "none")})");
                }
                else
                {
                    Cursor.lockState = CursorLockMode.None;
                    Cursor.visible = true;
                    Debug.Log("[PlayableMallController] Mode: Cinematic Cutscene");
                }
            }

            if (Input.GetKeyDown(KeyCode.Space))
                player.playablePaused = !player.playablePaused;

            if (Input.GetKeyDown(KeyCode.Escape))
            {
                if (Cursor.lockState == CursorLockMode.Locked)
                {
                    Cursor.lockState = CursorLockMode.None;
                    Cursor.visible = true;
                }
                else
                {
#if !UNITY_EDITOR
                    Application.Quit();
#endif
                }
            }

            if (m_Mode == ViewMode.FirstPerson)
            {
                m_Yaw += Input.GetAxis("Mouse X") * mouseSensitivity;
                m_Pitch = Mathf.Clamp(m_Pitch - Input.GetAxis("Mouse Y") * mouseSensitivity, -80f, 80f);
                Quaternion rot = Quaternion.Euler(m_Pitch, m_Yaw, 0f);
                mainCamera.transform.rotation = rot;

                float spd = walkSpeed * (Input.GetKey(KeyCode.LeftShift) ? sprintMultiplier : 1f);
                Vector3 move = rot * Vector3.forward * Input.GetAxis("Vertical") + rot * Vector3.right * Input.GetAxis("Horizontal");
                if (Input.GetKey(KeyCode.E)) move += Vector3.up * 0.7f;
                if (Input.GetKey(KeyCode.Q)) move += Vector3.down * 0.7f;
                m_ExplorerPos += move * (spd * Time.deltaTime);
                m_ExplorerPos.y = Mathf.Clamp(m_ExplorerPos.y, 0.4f, 6.0f);
                mainCamera.transform.position = m_ExplorerPos;
                mainCamera.fieldOfView = 60f;
            }
            else if (m_Mode == ViewMode.ThirdPerson)
            {
                m_Yaw += Input.GetAxis("Mouse X") * mouseSensitivity;
                m_Pitch = Mathf.Clamp(m_Pitch - Input.GetAxis("Mouse Y") * mouseSensitivity, -10f, 65f);

                Vector3 flatFwd = Quaternion.Euler(0f, m_Yaw, 0f) * Vector3.forward;
                Vector3 flatRight = Quaternion.Euler(0f, m_Yaw, 0f) * Vector3.right;
                float h = Input.GetAxis("Horizontal");
                float v = Input.GetAxis("Vertical");
                Vector3 moveDir = flatFwd * v + flatRight * h;
                if (moveDir.sqrMagnitude > 0.01f)
                {
                    moveDir.Normalize();
                    float spd = walkSpeed * (Input.GetKey(KeyCode.LeftShift) ? sprintMultiplier : 1f);
                    m_CharPos += moveDir * (spd * Time.deltaTime);
                    float targetYaw = Mathf.Atan2(moveDir.x, moveDir.z) * Mathf.Rad2Deg;
                    m_CharYaw = Mathf.LerpAngle(m_CharYaw, targetYaw, 10f * Time.deltaTime);
                }

                // Smoothly step up/down the escalator ramp plane (x=-2.4..3.3 -> y=0..2.75)
                if (Mathf.Abs(m_CharPos.z) < 0.75f && m_CharPos.x >= -2.4f && m_CharPos.x <= 3.3f)
                    m_CharPos.y = Mathf.Lerp(0.0f, 2.75f, Mathf.InverseLerp(-2.4f, 3.3f, m_CharPos.x));
                else if (m_CharPos.x > 3.3f)
                    m_CharPos.y = 2.75f;
                else if (m_CharPos.x < -2.4f)
                    m_CharPos.y = 0.0f;

                if (m_PlayerChar != null)
                {
                    if (!m_PlayerChar.activeSelf) m_PlayerChar.SetActive(true);
                    m_PlayerChar.transform.SetPositionAndRotation(m_CharPos, Quaternion.Euler(0f, m_CharYaw, 0f));
                }

                // Smooth third-person orbit camera trailing behind the character
                Quaternion camRot = Quaternion.Euler(m_Pitch, m_Yaw, 0f);
                Vector3 pivot = m_CharPos + Vector3.up * thirdPersonHeight;
                Vector3 camPos = pivot - camRot * Vector3.forward * thirdPersonDist;
                camPos.y = Mathf.Max(m_CharPos.y + 0.35f, camPos.y);
                mainCamera.transform.SetPositionAndRotation(camPos, camRot);
                mainCamera.fieldOfView = 55f;
            }
        }
    }
}
